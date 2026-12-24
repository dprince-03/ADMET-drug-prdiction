/**
 * How the numbers were produced, including where the model loses.
 *
 * Will render the active model card: architecture, the 22 endpoints with their metrics and
 * training sizes, the five-seed mean and standard deviation, and the endpoints where XGBoost beat
 * the fusion model. Those losses are published, not buried — negative results are the project's
 * substance, not its embarrassment (CLAUDE.md §4).
 *
 * Scaffold: renders a placeholder rather than throwing, and does not yet mount `ModelCard` —
 * Next prerenders routes at build time, so rendering an unimplemented component here would fail
 * `next build`.
 */

export const metadata = {
  title: "Methods — ADMET",
};

export default function MethodsPage() {
  return (
    <main>
      <h1>Methods</h1>
      <p className="muted">Not implemented yet.</p>
    </main>
  );
}
