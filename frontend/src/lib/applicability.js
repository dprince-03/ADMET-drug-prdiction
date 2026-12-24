/**
 * Applicability-domain banding and presentation.
 *
 * Separated from the component so the rules are unit-testable without a DOM. The decision and the
 * evidence behind it are in ADR-0010; the short version:
 *
 *   - The domain belongs to a MODEL, and there are 22 of them. Each endpoint carries its own band
 *     against its own calibrated threshold. The top-level block is a roll-up for the banner.
 *   - The threshold is the 5th percentile of each endpoint's own training nearest-neighbour
 *     similarity distribution, not a shared 0.3. It arrives in the response.
 *   - The band is coarse. Published rank correlation between fingerprint distance and actual error
 *     sits below 0.6 and in one study at 0.125. The copy below is written to say "structurally
 *     unlike the training data", never "this prediction is wrong" and never "this one is fine".
 */

/** @typedef {"in" | "edge" | "out"} Band */

/**
 * @typedef {object} DomainBand
 * @property {Band} level
 * @property {string} title
 * @property {string} body
 * @property {"none" | "warn" | "danger"} tone
 */

/** Ordered worst-first, so a roll-up can take the maximum severity. */
const SEVERITY = Object.freeze({ out: 2, edge: 1, in: 0 });

/**
 * Derive a band from a similarity and that endpoint's calibrated threshold.
 *
 * Used when a response carries the raw numbers but not a precomputed `band`. The server's own
 * `band` is preferred wherever it is present: the threshold rule is configurable server-side and
 * re-deriving it here would silently disagree the moment it changes.
 *
 * @param {number} maxTanimoto
 * @param {number} threshold
 * @returns {Band}
 */
export function bandFor(maxTanimoto, threshold) {
  if (maxTanimoto < threshold) return "out";
  if (maxTanimoto < threshold * 2) return "edge";
  return "in";
}

/**
 * Presentation for one endpoint's band.
 *
 * Note what the `in` case does NOT say. It does not say "reliable", "validated" or "confident" —
 * the measure cannot support any of those, and an interface that only speaks when worried teaches
 * users to read silence as approval.
 *
 * @param {Band} level
 * @param {{ nOut?: number, endpoints?: readonly string[] }} [context]
 * @returns {DomainBand}
 */
export function describeBand(level, context = {}) {
  const { nOut = 0, endpoints = [] } = context;
  const named = endpoints.slice(0, 3).join(", ");
  const andMore = endpoints.length > 3 ? ` and ${endpoints.length - 3} more` : "";

  switch (level) {
    case "out":
      return {
        level,
        tone: "danger",
        title:
          nOut > 0
            ? `Outside the training chemistry for ${nOut} endpoint${nOut === 1 ? "" : "s"}`
            : "Outside the training chemistry",
        body:
          `This molecule is structurally unlike anything those models learned from` +
          (named ? ` (${named}${andMore})` : "") +
          `. They will still return numbers, and those numbers may be badly wrong — a network ` +
          `extrapolates silently. Treat the affected rows as unquantified rather than as low values.`,
      };

    case "edge":
      return {
        level,
        tone: "warn",
        title: "Related chemistry, not close chemistry",
        body:
          `The nearest training molecules are recognisably related but not close analogues. ` +
          `Predictions here are weaker than the headline test metrics suggest, which were measured ` +
          `on compounds nearer the training distribution.`,
      };

    case "in":
    default:
      return {
        level: "in",
        tone: "none",
        title: "Within the training chemistry",
        body:
          `Close analogues of this molecule were in the training data, so each endpoint's test ` +
          `metric is a fair guide to its error here. That is a statement about structural ` +
          `similarity, not a validation of any individual number.`,
      };
  }
}

/**
 * Collapse per-endpoint applicability into one band for the page banner.
 *
 * Takes the worst band present, because a profile is only as trustworthy as its least supported
 * row, and the rows a reader cares about are usually the toxicity ones with the smallest datasets.
 *
 * Accepts either response shape: the per-endpoint form from ADR-0010, or a legacy top-level
 * roll-up. Returns `null` when neither is present, so the caller renders nothing rather than
 * inventing reassurance.
 *
 * @param {{ admet?: Record<string, { applicability?: { band?: Band, max_tanimoto_to_train?: number, threshold?: number } }>, applicability?: { worst_band?: Band, endpoints_out_of_domain?: readonly string[] } }} prediction
 * @returns {{ band: DomainBand, outOfDomain: string[] } | null}
 */
export function summariseApplicability(prediction) {
  const admet = prediction?.admet ?? {};
  const outOfDomain = [];
  let worst = null;

  for (const [key, payload] of Object.entries(admet)) {
    const ad = payload?.applicability;
    if (!ad) continue;

    const level =
      ad.band ??
      (typeof ad.max_tanimoto_to_train === "number" && typeof ad.threshold === "number"
        ? bandFor(ad.max_tanimoto_to_train, ad.threshold)
        : null);
    if (!level) continue;

    if (level === "out") outOfDomain.push(key);
    if (worst === null || SEVERITY[level] > SEVERITY[worst]) worst = level;
  }

  // Fall back to the top-level roll-up if no endpoint carried its own block.
  if (worst === null) {
    const rollup = prediction?.applicability;
    if (!rollup?.worst_band) return null;
    worst = rollup.worst_band;
    outOfDomain.push(...(rollup.endpoints_out_of_domain ?? []));
  }

  return {
    band: describeBand(worst, { nOut: outOfDomain.length, endpoints: outOfDomain }),
    outOfDomain,
  };
}

/** Short per-row label for the results table. */
export const BAND_LABEL = Object.freeze({
  in: "in domain",
  edge: "near edge",
  out: "out of domain",
});
