/**
 * Units, significant figures, tier logic.
 *
 * No number is rendered without its unit or its metric (17-FRONTEND §9). A bare "0.43" is not an
 * answer — whether it is log-scaled, a probability or cm/s changes what it means entirely, and a
 * reader who guesses wrong has been misled by the interface rather than the model.
 */

/**
 * @param {number} value
 * @param {{unit?: string, sigfigs?: number}} meta
 * @returns {string}
 */
export function formatValue(value, meta) {
  throw new Error('Not implemented');
}

/** Maps a value to its presentation tier for the endpoint it belongs to. */
export function tierFor(value, endpointMeta) {
  throw new Error('Not implemented');
}
