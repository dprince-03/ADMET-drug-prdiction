// Listen, handle signals, shut down gracefully.
//
// Graceful shutdown is not ceremony here: the batch worker and in-flight predictions hold
// database connections, and dropping them mid-request leaves jobs in a running state that
// nothing will ever finish.

function main() {
  throw new Error('Not implemented');
}

main();
