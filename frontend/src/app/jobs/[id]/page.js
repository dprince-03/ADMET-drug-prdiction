/**
 * One batch job: progress while it runs, results when it finishes, partial results in between.
 *
 * Reachable by a capability link — there are no user accounts (ADR-0011), so the job id in this
 * URL is what grants access to the results. That makes the id itself the credential, which is
 * why it must be unguessable rather than sequential.
 */

import JobProgress from "@/components/JobProgress";

export default function JobPage({ params }) {
  throw new Error('Not implemented');
}
