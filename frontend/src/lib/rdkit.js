/**
 * RDKit.js WASM initialisation. The module is held as a singleton.
 *
 * It is a ~30 MB download, so it loads lazily and only on routes that draw structures
 * (17-FRONTEND §9). Initialising it twice would pay that cost twice.
 *
 * Browser-side drawing only. Authoritative values — descriptors, druglikeness, predictions —
 * come from Python, so there is exactly one implementation of each number.
 */

let instance = null;
let pending = null;

/** Initialise once; concurrent callers share the same in-flight promise. */
export async function getRDKit() {
  throw new Error('Not implemented');
}
