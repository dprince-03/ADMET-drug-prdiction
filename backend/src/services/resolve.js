// Name resolution: OPSIN first, then PubChem, cached by normalised query, throttled.
//
// OPSIN first because it is offline and deterministic -- it parses systematic IUPAC names
// locally, so nothing leaves the machine for the cases it can handle. PubChem is the fallback
// for brand and common names, and it is a shared public service, so requests are rate-limited
// globally rather than per user.
//
// Negative results are cached too. A name nobody can resolve is asked for repeatedly.
//
// NOTE (unverified): PubChem renamed its SMILES property fields relatively recently; confirm
// whether the current field is `SMILES` or `CanonicalSMILES` against the live PUG-REST
// documentation before wiring it, and handle both.

export async function resolveName(query) {
  throw new Error('Not implemented');
}
