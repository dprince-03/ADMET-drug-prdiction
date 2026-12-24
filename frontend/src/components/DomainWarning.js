import { summariseApplicability } from "@/lib/applicability";

/**
 * The applicability-domain banner.
 *
 * The most consequential component in the app, and the one most likely to be softened by accident.
 * The argument, from 15-SCOPE-AND-LIMITS §3:
 *
 *   Novelty is fine. Distance from the training distribution is not. A molecule unlike anything in
 *   training still receives a confident number, and that number may be badly wrong. Neural networks
 *   extrapolate silently; they do not know what they have not seen.
 *
 * Shows the **worst** band across the 22 endpoints, because a profile is only as trustworthy as its
 * least supported row. The per-endpoint bands live in the results table. Banding, copy and the
 * reasoning for per-endpoint applicability are in `@/lib/applicability` and ADR-0010.
 *
 * Deliberately renders in all three bands, including `in`. An interface that speaks only when
 * worried teaches its reader that silence means validated.
 */

/**
 * @param {object} props
 * @param {Parameters<typeof summariseApplicability>[0]} props.prediction
 */
export default function DomainWarning({ prediction }) {
  const summary = summariseApplicability(prediction);

  if (!summary) {
    // No applicability data at all. Say so rather than implying the check passed.
    return (
      <div className="banner warn" role="status">
        <strong>Applicability not reported.</strong>{" "}
        <span className="small">
          This model release did not return a domain check, so there is nothing to say about whether
          these predictions sit inside the chemistry it learned from.
        </span>
      </div>
    );
  }

  const { band } = summary;

  return (
    <div
      className={band.tone === "none" ? "banner" : `banner ${band.tone}`}
      role={band.tone === "danger" ? "alert" : "status"}
    >
      <strong>{band.title}</strong>{" "}
      <span className="small">
        {band.body}{" "}
        <span className="muted">
          Measured as maximum ECFP4 Tanimoto similarity to each endpoint&rsquo;s own training fold.
          This is a coarse structural check, not a confidence interval — distance from training data
          is only weakly correlated with error.
        </span>
      </span>
    </div>
  );
}
