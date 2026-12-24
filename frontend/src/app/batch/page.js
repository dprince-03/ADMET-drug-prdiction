"use client";

import { useEffect, useState } from "react";
import { predictBatch, getJob, ApiError } from "@/lib/api";

/** 10-SERVING §3: the batch endpoint accepts up to 10,000 SMILES. */
const MAX_ROWS = 10_000;
const POLL_MS = 2_000;

/**
 * Batch prediction.
 *
 * Submits a list and polls the job. Batch work never runs in the request path (10-SERVING §S-3) —
 * the backend hands back a job id and a worker processes it, so this page's job is to submit, poll
 * and stay honest about progress.
 */
export default function BatchPage() {
  const [text, setText] = useState("");
  const [job, setJob] = useState(null);
  const [error, setError] = useState(null);
  const [pending, setPending] = useState(false);

  const lines = text
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean);
  const tooMany = lines.length > MAX_ROWS;

  const jobId = job?.id ?? null;
  const jobStatus = job?.status ?? null;
  const isRunning = jobStatus === "queued" || jobStatus === "running";

  // Polling is driven by the effect rather than by a self-scheduling callback: each render with a
  // running job queues exactly one timer, and the cleanup cancels it on unmount or on the next
  // status change. A recursive setTimeout inside a useCallback would capture a stale closure and
  // keep polling a job the user has already replaced.
  useEffect(() => {
    if (!jobId || !isRunning) return undefined;

    let cancelled = false;
    const timer = setTimeout(async () => {
      try {
        const next = await getJob(jobId);
        if (!cancelled) setJob(next);
      } catch (cause) {
        if (!cancelled) {
          setError(cause instanceof ApiError ? cause : new ApiError("server", String(cause)));
        }
      }
    }, POLL_MS);

    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [jobId, jobStatus, isRunning]);

  async function onSubmit(event) {
    event.preventDefault();
    if (lines.length === 0 || tooMany) return;

    setPending(true);
    setError(null);
    setJob(null);
    try {
      setJob(await predictBatch(lines));
    } catch (cause) {
      setError(cause instanceof ApiError ? cause : new ApiError("server", String(cause)));
    } finally {
      setPending(false);
    }
  }

  const progress = job && job.total ? Math.round(((job.completed ?? 0) / job.total) * 100) : 0;

  return (
    <div className="container">
      <h1 style={{ marginBottom: "0.25rem" }}>Batch prediction</h1>
      <p className="muted" style={{ marginTop: 0 }}>
        One SMILES string per line, up to {MAX_ROWS.toLocaleString()}. Processed by a worker; this
        page polls for progress.
      </p>

      <form onSubmit={onSubmit} style={{ margin: "1.5rem 0" }}>
        <label htmlFor="batch" className="small muted">
          SMILES, one per line
        </label>
        <textarea
          id="batch"
          rows={12}
          value={text}
          onChange={(e) => setText(e.target.value)}
          spellCheck={false}
          style={{ marginTop: "0.3rem", resize: "vertical" }}
          placeholder={"CC(=O)OC1=CC=CC=C1C(=O)O\nCN1C=NC2=C1C(=O)N(C)C(=O)N2C"}
        />
        <div
          style={{
            display: "flex",
            alignItems: "center",
            gap: "1rem",
            marginTop: "0.6rem",
          }}
        >
          <button type="submit" disabled={pending || lines.length === 0 || tooMany}>
            {pending ? "Submitting…" : `Submit ${lines.length.toLocaleString()} molecules`}
          </button>
          <span className={tooMany ? "small" : "small muted"} style={tooMany ? { color: "var(--danger-text)" } : undefined}>
            {tooMany
              ? `${lines.length.toLocaleString()} rows exceeds the ${MAX_ROWS.toLocaleString()} limit.`
              : `${lines.length.toLocaleString()} row${lines.length === 1 ? "" : "s"}`}
          </span>
        </div>
      </form>

      {error && (
        <div className="banner danger" role="alert">
          <strong>{error.message}</strong>
        </div>
      )}

      {job && (
        <div className="card">
          <h3 style={{ marginTop: 0, fontSize: "0.95rem" }}>
            Job <code>{job.id}</code>
          </h3>
          <p className="small" style={{ marginTop: 0 }}>
            Status: <strong>{job.status}</strong>
            {typeof job.completed === "number" && typeof job.total === "number" && (
              <>
                {" "}
                · {job.completed.toLocaleString()} of {job.total.toLocaleString()} ({progress}%)
              </>
            )}
          </p>
          <div
            aria-hidden="true"
            style={{ height: 6, background: "var(--border)", borderRadius: 3, overflow: "hidden" }}
          >
            <div style={{ width: `${progress}%`, height: "100%", background: "var(--accent)" }} />
          </div>
          {job.error && (
            <p className="small" style={{ color: "var(--danger-text)" }}>
              {job.error}
            </p>
          )}
          {job.status === "done" && (
            <p className="small muted" style={{ marginBottom: 0 }}>
              Each row carries its own applicability flag and the model version that produced it.
              Rows flagged out of domain should be read as unreliable regardless of their values.
            </p>
          )}
        </div>
      )}
    </div>
  );
}
