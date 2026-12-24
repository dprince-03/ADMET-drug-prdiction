// Redis. Keyed by canonical SMILES plus model version -- never by the raw input string, because
// two spellings of the same molecule must hit the same entry, and a new model version must not
// serve the previous version's numbers.

export async function get(key) {
  throw new Error('Not implemented');
}

export async function set(key, value, ttlSeconds) {
  throw new Error('Not implemented');
}
