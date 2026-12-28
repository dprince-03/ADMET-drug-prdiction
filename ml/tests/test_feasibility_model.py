"""The retrosynthesis seq2seq stack: vocabulary, encoder, attention, beam search, metrics."""

from __future__ import annotations

from pathlib import Path

import pytest
import torch

from admet.feasibility.beam import Beam, beam_search, beams_to_smiles
from admet.feasibility.building_blocks import canonical_set, load_building_blocks
from admet.feasibility.dataset import ReactionDataset, collate
from admet.feasibility.decoder import LuongAttention
from admet.feasibility.eval import canonical_reactants, top_k_accuracy
from admet.feasibility.seq2seq import RetrosynthesisSeq2Seq
from admet.feasibility.vocab import SPECIALS, ReactionVocab, build_vocab

SMILES = ["CCO.CCN", "c1ccccc1C(=O)O", "CC(=O)OC(C)=O", "CC(=O)Oc1ccccc1C(=O)O"]


@pytest.fixture
def vocab() -> ReactionVocab:
    return build_vocab(SMILES)


# ---------------------------------------------------------------- vocabulary


def test_specials_come_first(vocab: ReactionVocab) -> None:
    """Ids 0-3 are fixed, so a checkpoint's pad/bos/eos rows mean the same thing next time."""
    assert vocab.tokens[:4] == SPECIALS
    assert (vocab.pad_id, vocab.bos_id, vocab.eos_id, vocab.unk_id) == (0, 1, 2, 3)


def test_vocab_rejects_misordered_specials() -> None:
    with pytest.raises(ValueError, match="first 4 tokens"):
        ReactionVocab(tokens=("C", "<pad>", "<bos>", "<eos>", "<unk>"))


def test_round_trip(vocab: ReactionVocab) -> None:
    for smiles in SMILES:
        assert vocab.decode(vocab.encode(smiles)) == smiles


def test_unknown_symbols_become_unk_not_a_crash(vocab: ReactionVocab) -> None:
    """A symbol first seen at inference must degrade, not raise."""
    ids = vocab.encode("[Fe+2]")
    assert vocab.unk_id in ids


def test_decode_stops_at_eos(vocab: ReactionVocab) -> None:
    ids = [vocab.bos_id, *vocab.encode("CCO", add_special=False), vocab.eos_id]
    assert vocab.decode([*ids, *vocab.encode("CCN", add_special=False)]) == "CCO"


def test_decode_drops_padding(vocab: ReactionVocab) -> None:
    """A string containing "<pad>" is not a molecule and would fail parsing for the wrong reason."""
    ids = [vocab.pad_id, vocab.bos_id, *vocab.encode("CCO", add_special=False)]
    assert vocab.decode(ids) == "CCO"


def test_vocab_survives_a_save(vocab: ReactionVocab, tmp_path: Path) -> None:
    assert ReactionVocab.load(vocab.save(tmp_path / "v.json")).tokens == vocab.tokens


def test_min_count_keeps_ids_stable() -> None:
    """Frequency ordering means raising min_count truncates the tail, never reshuffles the head."""
    corpus = ["CCO"] * 5 + ["c1ccccc1"] * 3 + ["[Fe+2]"]
    common = build_vocab(corpus, min_count=1)
    pruned = build_vocab(corpus, min_count=2)
    assert pruned.tokens == common.tokens[: len(pruned)]


# ---------------------------------------------------------------- the model


def test_padding_does_not_change_the_embedding(vocab: ReactionVocab) -> None:
    """The same molecule padded to two widths must encode identically.

    Guards the packed-sequence handling. Without packing, the encoder's final state is the state
    after a run of <pad>, so a molecule's representation would depend on what else was in its
    batch -- which trains through quietly and is nearly invisible afterwards.
    """
    torch.manual_seed(0)
    model = RetrosynthesisSeq2Seq(len(vocab), embedding_dim=16, hidden_size=24, num_layers=1)
    model.eval()

    ids = vocab.encode("CCO")
    short = torch.tensor([ids + [vocab.pad_id] * 3])
    long = torch.tensor([ids + [vocab.pad_id] * 40])
    lengths = torch.tensor([len(ids)])

    with torch.no_grad():
        _, (hidden_short, _), _ = model.encode(short, lengths)
        _, (hidden_long, _), _ = model.encode(long, lengths)

    assert torch.allclose(hidden_short, hidden_long, atol=1e-6)


def test_embedding_is_shared_between_encoder_and_decoder(vocab: ReactionVocab) -> None:
    """13-FEASIBILITY §5 shares one embedding; two would double the parameters silently."""
    model = RetrosynthesisSeq2Seq(len(vocab), embedding_dim=16, hidden_size=24, num_layers=1)
    assert model.encoder.embedding is model.decoder.embedding


def test_attention_masks_padding_before_the_softmax() -> None:
    """Zeroing after the softmax would leave weights not summing to one."""
    torch.manual_seed(0)
    attention = LuongAttention(8)
    states = torch.randn(2, 5, 8)
    mask = torch.tensor([[True] * 5, [True, True, False, False, False]])

    _, weights = attention(torch.randn(2, 8), states, mask)

    assert torch.allclose(weights.sum(dim=-1), torch.ones(2), atol=1e-6)
    assert weights[1, 2:].sum().item() == pytest.approx(0.0, abs=1e-7)


def test_forward_shape(vocab: ReactionVocab) -> None:
    model = RetrosynthesisSeq2Seq(len(vocab), embedding_dim=16, hidden_size=24, num_layers=1)
    source = torch.tensor([vocab.encode("CCO"), vocab.encode("CCN")])
    logits = model(source, torch.tensor([source.size(1)] * 2), torch.tensor([[1, 5], [1, 6]]))
    assert logits.shape == (2, 2, len(vocab))


def test_parameter_count_is_in_the_documented_band() -> None:
    """13-FEASIBILITY §5 says roughly 25-35M at the specified sizes."""
    model = RetrosynthesisSeq2Seq(72)
    assert 20e6 < model.parameter_count < 40e6


# ---------------------------------------------------------------- beam search


def test_length_normalisation_prefers_the_longer_sequence() -> None:
    """Unnormalised, a beam favours short answers -- here, one-reactant over two."""
    short = Beam(tokens=(1, 5, 2), logprob=-3.0)
    long = Beam(tokens=(1, 5, 6, 7, 8, 2), logprob=-4.5)
    assert long.logprob < short.logprob
    assert long.score() > short.score()


def test_beam_returns_hypotheses_in_descending_score(vocab: ReactionVocab) -> None:
    torch.manual_seed(0)
    model = RetrosynthesisSeq2Seq(len(vocab), embedding_dim=16, hidden_size=24, num_layers=1)
    source = torch.tensor([vocab.encode("CCO")])
    beams = beam_search(model, source, torch.tensor([source.size(1)]), vocab, width=4, max_steps=8)

    scores = [beam.score() for beam in beams[0]]
    assert scores == sorted(scores, reverse=True)


def test_beam_decodes_to_strings(vocab: ReactionVocab) -> None:
    torch.manual_seed(0)
    model = RetrosynthesisSeq2Seq(len(vocab), embedding_dim=16, hidden_size=24, num_layers=1)
    source = torch.tensor([vocab.encode("CCO")])
    beams = beam_search(model, source, torch.tensor([source.size(1)]), vocab, width=3, max_steps=6)
    assert all(isinstance(text, str) for text in beams_to_smiles(beams[0], vocab))


def test_beam_handles_a_batch(vocab: ReactionVocab) -> None:
    torch.manual_seed(0)
    model = RetrosynthesisSeq2Seq(len(vocab), embedding_dim=16, hidden_size=24, num_layers=1)
    source = torch.tensor([vocab.encode("CCO"), vocab.encode("CCN")])
    beams = beam_search(
        model, source, torch.tensor([source.size(1)] * 2), vocab, width=3, max_steps=6
    )
    assert len(beams) == 2


# ---------------------------------------------------------------- metrics


def test_reactant_order_does_not_change_a_match() -> None:
    """`A.B` and `B.A` are the same answer."""
    assert canonical_reactants("CCO.CCN") == canonical_reactants("CCN.CCO")


def test_non_canonical_spelling_still_matches() -> None:
    assert canonical_reactants("OCC") == canonical_reactants("CCO")


def test_top_k_is_monotonic() -> None:
    metrics = top_k_accuracy([["CCN", "CCO", "CCC"]], ["CCO"])
    assert metrics.top_k[1] == 0.0
    assert metrics.top_k[3] == 1.0
    assert metrics.top_k[1] <= metrics.top_k[3] <= metrics.top_k[5]


def test_invalid_candidates_hold_their_rank() -> None:
    """At inference the beam IS what the user sees; sliding valid ones up would overstate top-k."""
    metrics = top_k_accuracy([["???", "CCO"]], ["CCO"])
    assert metrics.top_k[1] == 0.0
    assert metrics.invalid_rate == pytest.approx(0.5)


def test_invalid_rate_is_reported_alongside_accuracy() -> None:
    """§7: a 30% invalid rate is a different object from a 2% one at the same top-1."""
    metrics = top_k_accuracy([["not-a-molecule"] * 4], ["CCO"])
    assert metrics.invalid_rate == 1.0
    assert metrics.top_k[1] == 0.0


def test_mismatched_lengths_are_refused() -> None:
    with pytest.raises(ValueError, match="prediction lists for"):
        top_k_accuracy([["CCO"]], ["CCO", "CCN"])


# ---------------------------------------------------------------- catalogue and batching


def test_catalogue_compares_molecules_not_strings() -> None:
    """`OCC` and `CCO` are one molecule; comparing text would bias every verdict."""
    assert canonical_set(["OCC"]) == canonical_set(["CCO"])


def test_a_missing_catalogue_says_what_it_costs(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="one_step_short"):
        load_building_blocks(tmp_path / "absent.txt")


def test_collate_pads_to_the_batch_and_keeps_true_lengths(vocab: ReactionVocab) -> None:
    import pandas as pd

    frame = pd.DataFrame({"product": ["CCO", "CC(=O)Oc1ccccc1C(=O)O"], "reactants": ["CC", "CCN"]})
    dataset = ReactionDataset(frame, vocab)
    batch = collate([dataset[0], dataset[1]], pad_id=vocab.pad_id)

    assert batch["source"].shape[0] == 2
    assert batch["source_lengths"].tolist() == [
        len(vocab.encode("CCO")),
        len(vocab.encode("CC(=O)Oc1ccccc1C(=O)O")),
    ]
    assert batch["source"][0, batch["source_lengths"][0] :].eq(vocab.pad_id).all()


def test_dataset_refuses_a_frame_without_the_target(vocab: ReactionVocab) -> None:
    import pandas as pd

    with pytest.raises(ValueError, match="`product` and `reactants`"):
        ReactionDataset(pd.DataFrame({"product": ["CCO"]}), vocab)
