'use client';

/**
 * Shows candidate structures with drawings; the user picks before anything is predicted.
 *
 * **The confirmation step is not optional.** A name is ambiguous in ways a structure is not:
 * brand names map to combination products, common names map to several salts, and a resolver
 * returning one answer is not the same as there being one answer. Predicting the first match
 * would mean showing a user properties for a molecule they never chose and cannot see.
 *
 * So every candidate is rendered with its drawing, its source (OPSIN or PubChem) and its
 * confidence, and nothing proceeds until one is selected.
 */

/**
 * @param {object} props
 * @param {Array<{smiles: string, name: string, source: string, confidence: number}>} props.candidates
 * @param {(smiles: string) => void} props.onConfirm
 */
export default function ResolveConfirm({ candidates, onConfirm }) {
  throw new Error('Not implemented');
}
