"""Gated fusion over four paths, and the trunk (05-MODELS section 5).

    concat(gnn 256, lstm 256, image 128, descriptors 64) = 704
    sample gate = sigmoid(Linear(704 -> 4))   per molecule: "what does THIS molecule need?"
    global gate = sigmoid(Parameter(4))       per endpoint: "what does this ENDPOINT depend on?"
    trunk = Linear(704 -> 512) -> GELU -> Dropout(0.2) -> Linear(512 -> 256) -> GELU

Four paths, not three. The descriptor MLP is gated independently of the image CNN so the gate
heatmap can separate "this endpoint depends on bulk physicochemical properties" from "this endpoint
depends on the drawn structure" (06-EVALUATION section 5). Those are the two most different claims
the analysis can make, and merging them would throw away the comparison the project is built on.

The gate weights are the project's interesting output, not an implementation detail.

## The 2026-12-26 reparameterisation

The first version was `sigmoid(Linear(total_dim -> n_paths))` with PyTorch's default
initialisation and nothing else. Measured over 30 `gnn_lstm` runs it did not produce a weighting;
it produced a **winner**. Gate values sat at 0.0 or 1.0 and almost nowhere between, with a standard
deviation of ~0.55 across the five seeds of a single endpoint -- a different branch winning per
seed. That is a parameterisation fault, not a finding about molecular representations:

* With `total_dim` 512 and the default `U(-1/sqrt(fan_in), 1/sqrt(fan_in))` weights, the gate's
  pre-activation starts wide, so some paths begin near 0 or 1 before anything is learned.
* `sigmoid` gradient is `g(1-g)`, which vanishes at both ends. A path that starts shut gets almost
  no gradient to reopen, so the initial accident is self-reinforcing.
* Its features are then scaled by ~0, so the trunk stops depending on them, which removes the last
  pressure to reopen it. Winner-take-all feedback.

Three changes, each aimed at one link in that chain:

1. **Zero-initialised gate logits.** Every path starts at exactly `sigmoid(0) = 0.5`, where the
   sigmoid gradient is at its maximum. No path begins advantaged. Zeroing the weight matrix does
   not freeze learning here the way it would in a hidden layer: each gate row scales a different
   slice of the input, so the rows receive different gradients from the first step and the
   symmetry is broken by the structure rather than by the initialisation.
2. **Entropy regularisation.** A penalty on `log 2 - H(g)`, the Bernoulli entropy of each gate,
   which is zero when a gate sits at 0.5 and maximal when it saturates. This opposes the collapse
   directly instead of hoping initialisation avoids it.
3. **Branch dropout.** Each path is dropped at random per molecule during training, with at least
   one always surviving. A trunk that is periodically denied its favourite path cannot come to
   depend on it exclusively, so a path cannot be shut purely because it was shut early.

And one addition, which answers a different question rather than fixing a fault:

4. **A global learned scalar per path**, input-independent. The per-sample gate answers *what does
   this molecule need*; averaging it over a test set to make a per-endpoint claim conflates the two
   and, when the distribution is bimodal, reports a mean that describes no molecule in the set. The
   global scalar is the per-endpoint quantity, learned as one, and it is what the heatmap reads.
   Both are recorded.

While the per-sample distribution stays bimodal it is reported as a distribution -- quantiles and
saturated fractions -- never as a mean. `results/*.parquet` carries both.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

import torch
from torch import nn

#: Path order. Fixed, because the gate column index is written to `gates.parquet` and a reordering
#: would silently relabel every row of the published heatmap.
# `minimol` sits where `gnn` does -- it IS the graph view (ADR-0014), so a fusion config carries
# one or the other, never both. Listed here so the gate can weight it like any other path.
PATHS: tuple[str, ...] = ("gnn", "minimol", "lstm", "cnn", "descriptors")

#: Maximum Bernoulli entropy, at g = 0.5. The regularisation target.
MAX_ENTROPY = math.log(2.0)

#: The `_epoch` value meaning "not warming up". Larger than any run's epoch count by construction.
_RELEASED = 1_000_000_000


@dataclass(frozen=True)
class FusionOutput:
    """The trunk embedding, the gate weights that produced it, and the saturation penalty."""

    embedding: torch.Tensor
    """`[B, out_dim]`."""

    gates: torch.Tensor
    """`[B, n_paths]` per-sample gates, in `PATHS` order: what each molecule needs."""

    global_gates: torch.Tensor
    """`[n_paths]` input-independent gates: what the endpoint depends on. What the heatmap reads."""

    entropy_penalty: torch.Tensor
    """Scalar `log 2 - H(batch-mean gate)`: 0 when each path is used on half the batch on
    average, `log 2` when a path is used on all of it or none of it.

    LOAD BALANCING, not per-molecule flattening. Until 2026-12-27 this was
    `log 2 - mean_i H(g_i)` -- the mean over samples of each molecule's OWN entropy, which is
    maximised when every molecule sits at 0.5. Raising its weight would therefore have suppressed
    the per-molecule routing that four of five `caco2_wang` seeds were doing well, in order to
    damp the one seed that collapsed. The batch-mean form asks only that both branches be used
    ACROSS the batch and leaves each molecule free to route sharply, which is what a per-sample
    gate is for. This is the mixture-of-experts importance-loss formulation.

    Its gradient still vanishes once the batch mean itself saturates -- see `logit_penalty`.
    """

    logit_penalty: torch.Tensor
    """Scalar `mean(z^2)` over the gate logits: the restoring force that still works at the
    extremes.

    The entropy penalty alone cannot reopen a gate that has already shut. `dH/dz = -z * g(1-g)`,
    and `g(1-g)` is ~2e-9 at `z = 20` -- below float32 resolution, so the gradient is exactly
    zero and the term is inert precisely where it is most needed. That is intrinsic to the
    entropy function, not a numerical artefact, and it is why zero initialisation and branch
    dropout are prevention rather than cure. `mean(z^2)` has gradient `2z`, which GROWS with
    saturation, so a collapsed gate is pulled back.
    """


class GatedFusion(nn.Module):
    """Scale each path by a learned weight -- one per molecule and one per endpoint -- then run
    the trunk.

    The per-sample gate is computed from the *concatenation* of all paths rather than from each
    path alone, so it can express "use the graph view **because** the descriptors look like this":
    a per-molecule routing decision. The global gate is a plain parameter with no input at all, so
    it cannot express that and is not meant to -- it is the endpoint-level weighting, which is the
    thing the heatmap is actually asking about.

    Sigmoid, not softmax, for both. Softmax forces the weights to sum to one, which would make the
    paths compete: strengthening one necessarily weakens the others, and an endpoint that genuinely
    needs two views would have to give one up. Sigmoid lets every gate be high, or every gate be
    low, so "this endpoint needs nothing but descriptors" and "this endpoint needs all four" are
    both sayable. Note that this is also why the gates do not sum to 1 in the records, and why a
    reader should not expect them to.
    """

    def __init__(
        self,
        *,
        dims: dict[str, int] | None = None,
        trunk_hidden: int = 512,
        out_dim: int = 256,
        dropout: float = 0.2,
        gate_enabled: bool = True,
        branch_dropout: float = 0.1,
        global_gate: bool = True,
        gate_warmup_epochs: int = 0,
    ) -> None:
        super().__init__()
        self.dims = dict(dims or {"gnn": 256, "lstm": 256, "cnn": 128, "descriptors": 64})
        unknown = set(self.dims) - set(PATHS)
        if unknown:
            raise ValueError(f"unknown fusion path(s) {sorted(unknown)}; expected {list(PATHS)}")
        if not self.dims:
            raise ValueError("at least one fusion path is required")
        if not 0.0 <= branch_dropout < 1.0:
            raise ValueError(f"branch_dropout must be in [0, 1), got {branch_dropout}")
        if gate_warmup_epochs < 0:
            raise ValueError(f"gate_warmup_epochs must be >= 0, got {gate_warmup_epochs}")
        self.gate_warmup_epochs = int(gate_warmup_epochs)

        #: The training epoch, set by `AdmetLitModule.on_train_epoch_start` through `set_epoch`.
        #: Defaults to RELEASED, not to 0: a module reloaded from a checkpoint for a test pass
        #: never has an epoch set, and defaulting to 0 would hold its gate at 0.5 and silently
        #: report a half-weighted model as the trained one.
        self._epoch = _RELEASED

        # Iterated in PATHS order, not dict order, so the concatenation and the gate columns line up
        # regardless of how the config was written.
        self.active = tuple(path for path in PATHS if path in self.dims)
        self.total_dim = sum(self.dims[path] for path in self.active)
        self.out_dim = out_dim
        self.gate_enabled = gate_enabled
        self.branch_dropout = branch_dropout
        self.has_global_gate = global_gate

        self.gate = nn.Linear(self.total_dim, len(self.active))
        # Every path starts at sigmoid(0) = 0.5: no path advantaged, and the sigmoid gradient at
        # its maximum. See the module docstring for why this does not freeze learning.
        nn.init.zeros_(self.gate.weight)
        nn.init.zeros_(self.gate.bias)

        # The per-endpoint weighting, learned as one quantity instead of averaged out of the
        # per-molecule one. Also starts at 0.5.
        self.global_gate_logits = nn.Parameter(torch.zeros(len(self.active)))

        self.trunk = nn.Sequential(
            nn.Linear(self.total_dim, trunk_hidden),
            nn.GELU(),
            nn.Dropout(dropout),
            nn.Linear(trunk_hidden, out_dim),
            nn.GELU(),
        )

    def _keep_mask(self, batch_size: int, device: torch.device) -> torch.Tensor:
        """Branch dropout: `[B, n_paths]` of 0/1, with at least one path kept per molecule.

        Per molecule rather than per batch, which is the stronger constraint: the trunk cannot
        learn "the lstm path is absent this batch, ignore that column" as a batch-level rule.
        """
        paths = len(self.active)
        keep = (torch.rand(batch_size, paths, device=device) >= self.branch_dropout).float()
        # Dropping every path would hand the trunk a zero vector and a meaningless gradient. Where
        # that happened, keep one at random -- not a fixed one, which would privilege that path on
        # exactly the molecules where the choice was forced.
        empty = keep.sum(dim=1, keepdim=True) == 0
        if bool(empty.any()):
            rescue_index = torch.randint(paths, (batch_size, 1), device=device)
            rescue = torch.zeros_like(keep).scatter_(1, rescue_index, 1.0)
            keep = torch.where(empty, rescue, keep)
        return keep

    def forward(self, features: dict[str, torch.Tensor]) -> FusionOutput:
        """`features` maps path name to `[B, dim]`. Returns the trunk embedding and the gates."""
        missing = [path for path in self.active if path not in features]
        if missing:
            raise ValueError(f"fusion is missing input for path(s) {missing}")

        ordered = [features[path] for path in self.active]
        for path, tensor in zip(self.active, ordered, strict=True):
            if tensor.shape[-1] != self.dims[path]:
                raise ValueError(
                    f"path {path!r} produced {tensor.shape[-1]} features, expected "
                    f"{self.dims[path]}"
                )

        concatenated = torch.cat(ordered, dim=-1)
        batch_size = concatenated.shape[0]
        device = concatenated.device

        if not self.gate_enabled:
            # The ungated ablation: plain concatenation. Reported as all-ones so the records have
            # the same shape either way and the heatmap script needs no special case.
            ones = torch.ones(batch_size, len(self.active), device=device)
            return FusionOutput(
                embedding=self.trunk(concatenated),
                gates=ones,
                global_gates=torch.ones(len(self.active), device=device),
                entropy_penalty=torch.zeros((), device=device),
                logit_penalty=torch.zeros((), device=device),
            )

        sample_logits = self.gate(concatenated)
        sample_gates = torch.sigmoid(sample_logits)
        global_gates = (
            torch.sigmoid(self.global_gate_logits)
            if self.has_global_gate
            else torch.ones(len(self.active), device=device)
        )

        # Both penalties are computed BEFORE branch dropout: dropout is a training
        # perturbation, not something the gate should be penalised for.
        #
        # The entropy term is taken on the BATCH-MEAN gate, so its gradient reaches each sample
        # only through that mean (d/dg_i = (1/B) dH/dp). It pushes the batch's average use of a
        # path towards half and says nothing about where any individual molecule sits. The logit
        # term stays per-sample on purpose: at |z| ~ 3 (a gate of 0.95, healthy sharp routing) it
        # contributes ~0.009 at weight 1e-3, while at |z| ~ 20 (a dead gate) it contributes ~0.4
        # with a gradient of 2z that grows. It is a soft clamp on pathological logits, not a pull
        # towards 0.5.
        entropy_penalty = MAX_ENTROPY - _entropy_of_probability(sample_gates.mean(dim=0)).mean()
        logit_penalty = sample_logits.pow(2).mean()

        if self._epoch < self.gate_warmup_epochs:
            # WARMUP. Hold every gate at 0.5 so the branches learn under equal weighting before
            # the gate is allowed to choose between them.
            #
            # Why prevention and not a stronger penalty: `caco2_wang` seed 2 collapsed to the
            # graph branch (p10 0.953, p50 0.969, p90 0.980 -- every molecule the same) and its
            # best validation epoch was 8. It then ran 31 further epochs, 39 in all, and never
            # recovered. So the penalties were not short of time; they were short of GRADIENT,
            # exactly as `logit_penalty`'s docstring says -- the entropy term's gradient vanishes
            # at saturation, so it can prevent a collapse and cannot reverse one. Once a gate is
            # pinned, more epochs do not unpin it. Holding it shut until the branches are worth
            # choosing between is the intervention that acts before the gradient disappears, and
            # it leaves the four seeds that routed well (p90-p10 spreads of 0.37 to 0.91)
            # untouched.
            #
            # The gate network still receives gradient, but ONLY from the two penalties above,
            # since its output does not reach the prediction. Those drive the logits towards zero,
            # so the gate is released from 0.5 rather than from wherever it drifted.
            #
            # The weights reported are the ones actually applied, which during warmup are the held
            # values, not the computed ones: a recorded gate must be the gate that shaped the
            # prediction. Testing happens after training, so a test record is never held.
            sample_gates = torch.full_like(sample_gates, 0.5)
            if self.has_global_gate:
                global_gates = torch.full_like(global_gates, 0.5)

        weights = sample_gates * global_gates.unsqueeze(0)
        if self.training and self.branch_dropout > 0.0 and len(self.active) > 1:
            weights = weights * self._keep_mask(batch_size, device)

        # Scale each path's slice by its own weight, then re-concatenate.
        scaled = [tensor * weights[:, index : index + 1] for index, tensor in enumerate(ordered)]
        gated = torch.cat(scaled, dim=-1)

        return FusionOutput(
            embedding=self.trunk(gated),
            gates=sample_gates,
            global_gates=global_gates,
            entropy_penalty=entropy_penalty,
            logit_penalty=logit_penalty,
        )

    def gate_names(self) -> tuple[str, ...]:
        """Column names for the per-sample gates, in the order `forward` emits them."""
        return tuple(f"gate_{path}" for path in self.active)

    def set_epoch(self, epoch: int) -> None:
        """Tell the gate which training epoch it is, for the warmup hold.

        Called from `AdmetLitModule.on_train_epoch_start`. Nothing else sets it, so a module that
        is only being tested stays released -- see `_epoch` in `__init__`.
        """
        self._epoch = int(epoch)

    @property
    def gate_is_held(self) -> bool:
        """Whether the gate is currently pinned at 0.5 by the warmup."""
        return self._epoch < self.gate_warmup_epochs

    def gate_parameter_names(self) -> tuple[str, ...]:
        """The parameters that ARE the gate, as `named_parameters` spells them locally.

        Returned rather than matched by substring so the optimiser's param groups cannot drift
        from the module. `trunk.0.weight` does not contain "gate" today, but a reader adding a
        `gate_norm` or renaming the trunk would silently change which tensors get the gate's
        learning rate, and the symptom -- a heatmap that reads "all branches equal" -- looks
        like a finding rather than a bug.
        """
        if not self.gate_enabled:
            # Both tensors exist whatever the configuration, but an ungated run applies neither,
            # so neither receives a gradient. Returning them would put parameters that cannot
            # learn into the group whose whole purpose is to make them learn faster.
            return ()
        names = ["gate.weight", "gate.bias"]
        if self.has_global_gate:
            names.append("global_gate_logits")
        return tuple(names)

    def global_gate_names(self) -> tuple[str, ...]:
        """Column names for the per-endpoint gates."""
        return tuple(f"global_gate_{path}" for path in self.active)


def summarise_gates(
    gates: torch.Tensor,
    names: Sequence[str],
    *,
    global_gates: torch.Tensor | None = None,
    global_names: Sequence[str] | None = None,
    saturated: float = 0.1,
) -> dict[str, float]:
    """Summarise `[N, n_paths]` per-sample gates as a DISTRIBUTION, not a mean.

    A mean is the wrong summary for a bimodal variable: a gate that is 0 on half the molecules and
    1 on the other half reports 0.5, which describes none of them and reads as "mildly useful".
    So each path gets its quantiles and the fraction of molecules at each extreme, and
    `_saturation` -- the fraction outside `[saturated, 1 - saturated]` -- is the one number that
    says whether the mean may be read at all. A value near 1.0 means it may not.

    The mean is still recorded under the bare path name, because the records written before
    2026-12-26 carry that key and the comparison against them has to remain possible.
    """
    if gates.ndim != 2:
        raise ValueError(f"expected [N, n_paths] gates, got shape {tuple(gates.shape)}")
    if gates.shape[1] != len(names):
        raise ValueError(f"{gates.shape[1]} gate columns but {len(names)} names")

    values = gates.detach().float().cpu()
    quantiles = torch.tensor([0.1, 0.5, 0.9])
    summary: dict[str, float] = {}
    for index, name in enumerate(names):
        column = values[:, index]
        p10, p50, p90 = torch.quantile(column, quantiles).tolist()
        shut = float((column < saturated).float().mean())
        react = float((column > 1.0 - saturated).float().mean())
        summary[name] = float(column.mean())
        summary[f"{name}_p10"] = p10
        summary[f"{name}_p50"] = p50
        summary[f"{name}_p90"] = p90
        summary[f"{name}_frac_shut"] = shut
        summary[f"{name}_frac_open"] = react
        summary[f"{name}_saturation"] = shut + react

    if global_gates is not None and global_names is not None:
        flat = global_gates.detach().float().cpu().flatten().tolist()
        if len(flat) != len(global_names):
            raise ValueError(f"{len(flat)} global gates but {len(global_names)} names")
        summary.update(dict(zip(global_names, flat, strict=True)))
    return summary


def _entropy_of_probability(probability: torch.Tensor, *, eps: float = 1e-7) -> torch.Tensor:
    """`-p log p - (1-p) log(1-p)` for a probability, not a logit.

    The batch-mean gate is an average of sigmoids, so it arrives as a probability and cannot go
    back through `logsigmoid`. Clamped away from the boundary because `log 0` is not finite; the
    gradient there is large but bounded, which is correct -- a batch mean reaching 0 or 1 means
    every molecule saturated the same way, which is the collapse this term exists to penalise.
    """
    clamped = probability.clamp(eps, 1.0 - eps)
    return -(clamped * clamped.log() + (1.0 - clamped) * (1.0 - clamped).log())


def _bernoulli_entropy(logits: torch.Tensor) -> torch.Tensor:
    """`-g log g - (1-g) log(1-g)` for `g = sigmoid(logits)`, elementwise.

    Taken from the LOGITS, not from `g`, and expressed through `logsigmoid`:

        H = -g * logsigmoid(z) - (1 - g) * logsigmoid(-z)

    `log(sigmoid(z))` is computed directly and stays finite for any `z`, whereas `g.log()` on a
    `g` that has rounded to 0.0 or 1.0 gives `-inf`. An earlier version clamped `g` into
    `[1e-6, 1 - 1e-6]` instead, which kept the value finite but also made the gradient exactly
    zero outside the clamp -- silently inert at the saturation it was added to prevent.
    """
    gates = torch.sigmoid(logits)
    return -(
        gates * torch.nn.functional.logsigmoid(logits)
        + (1.0 - gates) * torch.nn.functional.logsigmoid(-logits)
    )
