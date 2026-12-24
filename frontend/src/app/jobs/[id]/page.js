/**
 * One batch job: progress while it runs, results when it finishes, partial results in between.
 *
 * Reachable by a capability link — there are no user accounts (ADR-0011), so the job id in this
 * URL is what grants access to the results. That makes the id itself the credential, which is why
 * it must be unguessable rather than sequential.
 *
 * Scaffold: renders a placeholder rather than throwing, and does not yet mount `JobProgress`.
 */

export default async function JobPage({ params }) {
  const { id } = await params;
  return (
    <main>
      <h1>Job</h1>
      <p className="muted">Not implemented yet. Requested job: {id}</p>
    </main>
  );
}
