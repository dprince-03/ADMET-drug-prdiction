// RDKit.js (WASM) -- validation and canonicalisation ONLY.
//
// The browser and the backend may both parse a SMILES to check it is well formed and to
// canonicalise it. Neither computes an authoritative value: descriptors, druglikeness and
// predictions all come from Python, so there is exactly one implementation of each number
// (CLAUDE.md stack table: "Computing authoritative values in JS" is listed under Not).

export async function isValidSmiles(smiles) {
  throw new Error('Not implemented');
}

export async function canonicalise(smiles) {
  throw new Error('Not implemented');
}
