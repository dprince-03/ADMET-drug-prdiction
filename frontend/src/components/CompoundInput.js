'use client';

/**
 * Accepts either a SMILES string or a name, and works out which.
 *
 * Asking a user to know the difference is a poor greeting (17-FRONTEND §3a). Someone with
 * "Panadol Extra" in mind should not have to learn what a SMILES is before getting an answer.
 *
 * Detection routes the input: a structure goes to `/v1/validate`, a name to `/v1/resolve`.
 * Neither path predicts anything yet — a resolved name must pass through `ResolveConfirm` and be
 * confirmed by the user first (FR-40). Resolution and prediction are always separate requests.
 */

/**
 * @param {object} props
 * @param {(value: {kind: 'smiles'|'name', value: string}) => void} props.onSubmit
 * @param {boolean} [props.disabled]
 */
export default function CompoundInput({ onSubmit, disabled = false }) {
  throw new Error('Not implemented');
}
