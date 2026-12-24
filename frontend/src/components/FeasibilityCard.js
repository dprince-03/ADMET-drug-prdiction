/**
 * The synthetic feasibility verdict.
 *
 * Three rules from 13-FEASIBILITY §6 and 15-SCOPE-AND-LIMITS §6 are encoded here rather than left
 * to whoever writes the copy later:
 *
 *   1. There are **three** verdicts, not two. `unknown` means the model produced nothing
 *      chemically valid — a statement about the model, not about the molecule. It must never be
 *      rendered as "cannot be made".
 *   2. The measured top-1 accuracy travels with the verdict, always. A feasibility verdict without
 *      its accuracy invites a coin-flip to be read as a fact.
 *   3. One step only. It proposes immediate precursors, not a route.
 */

/** @type {Record<string, { title: string, tone: string, body: string }>} */
const VERDICTS = {
  feasible: {
    title: "A one-step route was found",
    tone: "ok",
    body: "At least one predicted reactant set consists entirely of purchasable building blocks.",
  },
  one_step_short: {
    title: "One step short",
    tone: "warn",
    body: "A plausible reaction was predicted, but its inputs would themselves need making. This is not a negative result — it means the search stopped one step early.",
  },
  unknown: {
    title: "No conclusion",
    tone: "warn",
    body: "The model produced nothing chemically valid for this molecule. That is a statement about the model, not evidence that the molecule cannot be made.",
  },
};

/**
 * @param {object} props
 * @param {{ verdict: string, candidates?: Array<Record<string, unknown>>, model_top1_accuracy?: number, model_version?: string }} [props.feasibility]
 */
export default function FeasibilityCard({ feasibility }) {
  if (!feasibility) {
    return (
      <div className="card">
        <h3 style={{ marginTop: 0, fontSize: "0.95rem" }}>Synthetic feasibility</h3>
        <p className="muted small" style={{ marginBottom: 0 }}>
          Not available in this model release.
        </p>
      </div>
    );
  }

  const verdict = VERDICTS[feasibility.verdict] ?? {
    title: feasibility.verdict,
    tone: "warn",
    body: "Unrecognised verdict — this build predates the model release.",
  };

  const accuracy = feasibility.model_top1_accuracy;
  const candidates = feasibility.candidates ?? [];

  return (
    <div className="card">
      <h3 style={{ marginTop: 0, fontSize: "0.95rem" }}>Synthetic feasibility</h3>

      <p style={{ fontWeight: 600, margin: "0 0 0.25rem", color: verdict.tone === "ok" ? "var(--ok)" : "var(--text)" }}>
        {verdict.title}
      </p>
      <p className="small" style={{ marginTop: 0 }}>
        {verdict.body}
      </p>

      {candidates.length > 0 && (
        <>
          <h4 className="small" style={{ marginBottom: "0.35rem" }}>
            Predicted precursors
          </h4>
          <ul className="small mono" style={{ paddingLeft: "1.1rem", margin: 0 }}>
            {candidates.slice(0, 5).map((candidate, i) => (
              <li key={i} style={{ wordBreak: "break-all", marginBottom: "0.2rem" }}>
                {String(candidate.reactants ?? "—")}
                {candidate.all_purchasable === true && (
                  <span className="muted"> · all purchasable</span>
                )}
              </li>
            ))}
          </ul>
        </>
      )}

      <p className="small muted" style={{ marginBottom: 0, marginTop: "0.9rem" }}>
        {typeof accuracy === "number" ? (
          <>
            This model&rsquo;s measured top-1 accuracy is <strong>{(accuracy * 100).toFixed(0)}%</strong>,
            so roughly {(accuracy * 100).toFixed(0)} of every 100 verdicts match the recorded
            reaction exactly.{" "}
          </>
        ) : (
          <>The model&rsquo;s measured accuracy was not reported with this release. Treat the verdict as unquantified. </>
        )}
        One step only — this is a feasibility signal, not a synthesis route, and it says nothing
        about conditions, yield or scale.
      </p>
    </div>
  );
}
