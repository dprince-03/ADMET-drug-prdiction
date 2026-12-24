// Optional API keys, for when IP limiting is not enough (ADR-0011). Keys are stored hashed;
// a leaked database must not hand over working credentials.

export function apiKey(options = {}) {
  throw new Error('Not implemented');
}
