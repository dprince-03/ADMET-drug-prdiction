"use client";

import { useState } from "react";
import { predict, ApiError, apiBaseUrl } from "@/lib/api";
import MoleculeViewer from "@/components/MoleculeViewer";
import AdmetTable from "@/components/AdmetTable";
import FeasibilityCard from "@/components/FeasibilityCard";
import DruglikenessCard from "@/components/DruglikenessCard";
import DomainWarning from "@/components/DomainWarning";

/** Aspirin — the molecule the phase-1 gate is specified against (13 atoms, 26 directed edges). */
const EXAMPLE = "CC(=O)OC1=CC=CC=C1C(=O)O";

/**
 * Single-molecule prediction.
 *
 * Client component: the whole page is one form and its result, so there is nothing to render on
 * the server, and the API base URL is a browser-side origin by design (no proxying — 10-SERVING §8).
 */
export default function HomePage() {
  const [smiles, setSmiles] = useState("");
  const [result, setResult] = useState(null);
  const [error, setError] = useState(null);
  const [pending, setPending] = useState(false);

  async function onSubmit(event) {
    event.preventDefault();
    const trimmed = smiles.trim();
    if (!trimmed) return;

    setPending(true);
    setError(null);
    setResult(null);
    try {
      setResult(await predict(trimmed));
    } catch (cause) {
      setError(cause instanceof ApiError ? cause : new ApiError("server", String(cause)));
    } finally {
      setPending(false);
    }
  }

  return (
    <div className="container">
      <h1 style={{ marginBottom: "0.25rem" }}>ADMET profile</h1>
      <p className="muted" style={{ marginTop: 0 }}>
        One molecule as a SMILES string. Returns 22 ADMET endpoints, a synthetic feasibility
        verdict and computed drug-likeness.
      </p>

      <form onSubmit={onSubmit} style={{ margin: "1.5rem 0" }}>
        <label htmlFor="smiles" className="small muted">
          SMILES
        </label>
        <div style={{ display: "flex", gap: "0.6rem", marginTop: "0.3rem" }}>
          <input
            id="smiles"
            type="text"
            value={smiles}
            onChange={(e) => setSmiles(e.target.value)}
            placeholder={EXAMPLE}
            spellCheck={false}
            autoComplete="off"
          />
          <button type="submit" disabled={pending || smiles.trim().length === 0}>
            {pending ? "Scoring…" : "Predict"}
          </button>
        </div>
        <p className="small muted" style={{ marginTop: "0.4rem" }}>
          A structure, not a name — &ldquo;aspirin&rdquo; will not parse.{" "}
          <button
            type="button"
            className="secondary"
            style={{ padding: 0, border: "none", background: "none", textDecoration: "underline" }}
            onClick={() => setSmiles(EXAMPLE)}
          >
            Use aspirin
          </button>
        </p>
      </form>

      {error && <ErrorBanner error={error} />}

      {result && (
        <>
          <DomainWarning prediction={result} />

          <div
            style={{
              display: "grid",
              gridTemplateColumns: "minmax(0, 1fr) minmax(0, 1fr)",
              gap: "1.25rem",
              alignItems: "start",
              marginBottom: "1.5rem",
            }}
          >
            <div>
              <MoleculeViewer smiles={result.canonical_smiles} />
              <p className="small muted mono" style={{ wordBreak: "break-all" }}>
                {result.canonical_smiles}
                <br />
                {result.inchikey}
              </p>
            </div>
            <DruglikenessCard druglikeness={result.druglikeness} />
          </div>

          <FeasibilityCard feasibility={result.feasibility} />

          <h2 style={{ marginTop: "2.5rem" }}>ADMET endpoints</h2>
          <AdmetTable admet={result.admet} />

          <p className="small muted">
            Model version <code>{result.model_version}</code>. {result.disclaimer}
          </p>
        </>
      )}
    </div>
  );
}

/**
 * Error presentation, by kind.
 *
 * 10-SERVING §S-8 requires a down inference service to be distinguishable from bad input: one is
 * worth retrying, the other is not, and conflating them teaches users to retry things that will
 * never work.
 *
 * @param {{ error: ApiError }} props
 */
function ErrorBanner({ error }) {
  const copy = {
    invalid_input: "That SMILES string could not be parsed. Check for an unbalanced ring closure or bracket.",
    unavailable: "The prediction service is not reachable. Cached results and batch job status still work.",
    rate_limited: "Too many requests. Wait a moment and try again.",
    timeout: "The backend did not respond in time.",
    network: `Could not reach the backend at ${apiBaseUrl}. Is it running?`,
    contract: "The backend returned a response that does not match its own schema. This is a bug, not bad input.",
    not_found: "Not found.",
    server: "The backend failed to handle that request.",
  }[error.kind];

  return (
    <div className={error.kind === "invalid_input" ? "banner warn" : "banner danger"} role="alert">
      <strong>{copy ?? "Something went wrong."}</strong>
      {error.message && copy !== error.message && (
        <>
          <br />
          <span className="small">{error.message}</span>
        </>
      )}
    </div>
  );
}
