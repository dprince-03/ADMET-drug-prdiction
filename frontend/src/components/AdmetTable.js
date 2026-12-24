import { endpointMeta, groupByStage } from "@/lib/endpoints";
import { BAND_LABEL, bandFor } from "@/lib/applicability";

/**
 * The 22 ADMET predictions, grouped by stage.
 *
 * The rule this component exists to enforce (15-SCOPE-AND-LIMITS §7 and §11): **every prediction
 * renders beside its endpoint's measured test metric and its training-set size.** DILI learned
 * from 475 compounds and CYP2D6 inhibition from 13,130; presenting those two numbers in the same
 * typeface with no further information would imply they are equally trustworthy, and they are not
 * by a wide margin.
 *
 * A single headline figure is deliberately impossible here. The 22 endpoints use four different
 * metrics and are not averageable (15-SCOPE §9).
 *
 * The domain column is per endpoint for the same reason the metric column is: each endpoint is its
 * own model with its own training fold, so a molecule can be in domain for CYP2D6 (13,130
 * compounds) and out of it for DILI (475). ADR-0010.
 */

/**
 * Pull the test metric out of an endpoint's payload.
 *
 * The API reports it under a metric-specific key — `test_mae`, `test_auroc`, `test_auprc`,
 * `test_spearman` (10-SERVING §3) — so the key is derived from the metric rather than guessed.
 *
 * @param {Record<string, unknown>} payload
 * @param {string} metric
 * @returns {number | null}
 */
function testMetric(payload, metric) {
  const value = payload[`test_${metric.toLowerCase()}`];
  return typeof value === "number" ? value : null;
}

/**
 * Resolve an endpoint's applicability band, preferring the server's own verdict.
 *
 * The threshold rule is configurable server-side, so re-deriving the band here would disagree with
 * the API the moment it changes. Falls back to deriving it only when the raw numbers are present
 * without a band.
 *
 * @param {Record<string, unknown>} payload
 * @returns {{ level: string, similarity: number | null, threshold: number | null } | null}
 */
function domainFor(payload) {
  const ad = payload?.applicability;
  if (!ad) return null;

  const similarity = typeof ad.max_tanimoto_to_train === "number" ? ad.max_tanimoto_to_train : null;
  const threshold = typeof ad.threshold === "number" ? ad.threshold : null;
  const level = ad.band ?? (similarity !== null && threshold !== null ? bandFor(similarity, threshold) : null);

  return level ? { level, similarity, threshold } : null;
}

/**
 * @param {number} value
 * @param {string} task
 */
function formatValue(value, task) {
  if (typeof value !== "number" || Number.isNaN(value)) return "—";
  // A classification head emits a probability; three decimals is already more than it can justify.
  return task === "classification" ? value.toFixed(3) : value.toFixed(2);
}

/**
 * @param {object} props
 * @param {Record<string, { value: number, task: string, units?: string } & Record<string, unknown>>} props.admet
 */
export default function AdmetTable({ admet }) {
  const groups = groupByStage(Object.keys(admet));

  if (groups.length === 0) {
    return <p className="muted">No ADMET endpoints in this response.</p>;
  }

  return (
    <div>
      {groups.map(({ stage, keys }) => (
        <section key={stage} style={{ marginBottom: "2rem" }}>
          <h3 style={{ marginBottom: "0.5rem", fontSize: "0.95rem" }}>{stage}</h3>
          <table>
            <thead>
              <tr>
                <th scope="col">Endpoint</th>
                <th scope="col" style={{ textAlign: "right" }}>
                  Prediction
                </th>
                <th scope="col">Units</th>
                <th scope="col" style={{ textAlign: "right" }}>
                  Test metric
                </th>
                <th scope="col" style={{ textAlign: "right" }}>
                  Trained on
                </th>
                <th scope="col">Domain</th>
              </tr>
            </thead>
            <tbody>
              {keys.map((key) => {
                const meta = endpointMeta(key);
                const payload = admet[key];
                const measured = testMetric(payload, meta.metric);

                return (
                  <tr key={key}>
                    <th scope="row" style={{ fontWeight: 400, textTransform: "none", color: "var(--text)" }}>
                      <span title={meta.meaning}>{meta.label}</span>
                      <br />
                      <code className="small muted">{key}</code>
                    </th>
                    <td className="num">{formatValue(payload.value, payload.task ?? meta.task)}</td>
                    <td className="small muted">
                      {meta.task === "classification" ? "probability" : (payload.units ?? meta.units ?? "—")}
                    </td>
                    <td className="num small">
                      {measured === null ? (
                        <span className="muted" title="The model card did not report this metric.">
                          not reported
                        </span>
                      ) : (
                        <>
                          {meta.metric} {measured.toFixed(3)}
                        </>
                      )}
                    </td>
                    <td className="num small muted">{meta.nTrain ? meta.nTrain.toLocaleString() : "—"}</td>
                    <td className="small">
                      <DomainCell domain={domainFor(payload)} />
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </section>
      ))}

      <p className="small muted">
        Metrics differ by endpoint and are not comparable across rows: MAE is lower-is-better,
        Spearman, AUROC and AUPRC are higher-is-better. There is deliberately no aggregate score —
        averaging four different metrics over 22 endpoints would not mean anything.
      </p>
      <p className="small muted">
        Each endpoint has its own training fold, its own calibrated similarity threshold and so its
        own domain: a molecule can be in domain for one row and out of it for the next. The check is
        structural distance only, and correlates with error far less strongly than its crispness
        suggests.
      </p>
    </div>
  );
}

/**
 * One endpoint's domain band.
 *
 * `out` is the only state that gets colour. Colouring `in` green would read as a per-row guarantee,
 * which is exactly the over-claim ADR-0010 argues against.
 *
 * @param {{ domain: { level: string, similarity: number | null, threshold: number | null } | null }} props
 */
function DomainCell({ domain }) {
  if (!domain) return <span className="muted">—</span>;

  const { level, similarity, threshold } = domain;
  const detail =
    similarity !== null
      ? `Tanimoto ${similarity.toFixed(2)}${threshold !== null ? ` against a threshold of ${threshold.toFixed(2)}` : ""}`
      : undefined;

  return (
    <span
      title={detail}
      style={level === "out" ? { color: "var(--danger-text)", fontWeight: 600 } : undefined}
    >
      {BAND_LABEL[level] ?? level}
      {similarity !== null && <span className="muted"> · {similarity.toFixed(2)}</span>}
    </span>
  );
}
