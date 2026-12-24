'use client';

/**
 * `/v1/endpoints` fetched once and held in a context provider.
 *
 * Nothing about the 22 endpoints should be hardcoded in the frontend — labels, units, metrics
 * and training sizes all come from the API, so a new model release updates the UI without a
 * frontend deploy (17-FRONTEND §4, §9).
 *
 * NOTE — unresolved conflict: `src/lib/endpoints.js` currently holds a frozen `ENDPOINTS` array
 * with exactly those values hardcoded, which is what this provider exists to replace. Both
 * cannot be the source of truth. Resolving it means either demoting that array to a
 * render-before-fetch fallback, or deleting it; that is a change to working code, so it is
 * flagged here rather than decided silently.
 */

/**
 * @param {object} props
 * @param {React.ReactNode} props.children
 */
export function EndpointsProvider({ children }) {
  throw new Error('Not implemented');
}

export function useEndpoints() {
  throw new Error('Not implemented');
}
