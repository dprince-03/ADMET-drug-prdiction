/**
 * The only place this app talks to the backend.
 *
 * 08-REPO-STRUCTURE §"Module boundaries": `frontend/` reaches the backend only through this file —
 * one place to change the base URL, one place to assert response shapes. No component calls
 * `fetch` directly, and nothing here ever calls `ml/server` (the backend owns auth, caching,
 * persistence and rate limiting).
 *
 * Why the assertions below exist at all: there is no TypeScript (CR-8), so nothing checks that the
 * backend's response matches `backend/openapi.yaml`. In a typed repo the compiler catches drift;
 * here, runtime validation is the only thing that does — on both ends. The backend validates with
 * `ajv`; this file asserts the shape before any of it reaches a component (ADR-0009, 10-SERVING §5).
 */

/** Build-time, not run-time: NEXT_PUBLIC_* is inlined at build (10-SERVING §8). */
const BASE_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8080";

/** How long to wait before deciding the backend is simply not there. */
const TIMEOUT_MS = 15_000;

/**
 * A failure the UI can branch on without parsing message strings.
 *
 * `kind` matters because 10-SERVING §S-8 requires different treatment per case: an unreachable
 * inference service is a temporary 503 that should invite a retry, while an invalid SMILES is the
 * user's input and should not.
 */
export class ApiError extends Error {
  /**
   * @param {"network" | "timeout" | "invalid_input" | "unavailable" | "not_found" | "rate_limited" | "server" | "contract"} kind
   * @param {string} message
   * @param {{ status?: number, detail?: unknown }} [extra]
   */
  constructor(kind, message, extra = {}) {
    super(message);
    this.name = "ApiError";
    this.kind = kind;
    this.status = extra.status;
    this.detail = extra.detail;
  }
}

/**
 * @param {number} status
 * @param {unknown} body
 * @returns {ApiError}
 */
function errorForStatus(status, body) {
  const detail = typeof body === "object" && body !== null ? body : undefined;
  const message =
    (detail && typeof detail.message === "string" && detail.message) ||
    (detail && typeof detail.error === "string" && detail.error) ||
    `Request failed with status ${status}`;

  if (status === 422 || status === 400) return new ApiError("invalid_input", message, { status, detail });
  if (status === 404) return new ApiError("not_found", message, { status, detail });
  if (status === 429) return new ApiError("rate_limited", message, { status, detail });
  if (status === 503) {
    return new ApiError(
      "unavailable",
      "The prediction service is not reachable right now. Cached results and job status still work.",
      { status, detail },
    );
  }
  return new ApiError("server", message, { status, detail });
}

/**
 * @param {string} path
 * @param {RequestInit} [init]
 * @returns {Promise<unknown>}
 */
async function request(path, init = {}) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), TIMEOUT_MS);

  let response;
  try {
    response = await fetch(`${BASE_URL}${path}`, {
      ...init,
      signal: controller.signal,
      headers: { Accept: "application/json", ...(init.headers ?? {}) },
      // Cross-origin by design; the backend allows this origin explicitly (10-SERVING §8).
      mode: "cors",
      cache: "no-store",
    });
  } catch (cause) {
    if (cause instanceof Error && cause.name === "AbortError") {
      throw new ApiError("timeout", `The backend did not respond within ${TIMEOUT_MS / 1000}s.`);
    }
    throw new ApiError("network", `Could not reach the backend at ${BASE_URL}.`, { detail: cause });
  } finally {
    clearTimeout(timer);
  }

  let body = null;
  const text = await response.text();
  if (text) {
    try {
      body = JSON.parse(text);
    } catch {
      if (response.ok) {
        throw new ApiError("contract", "The backend returned a body that is not valid JSON.");
      }
    }
  }

  if (!response.ok) throw errorForStatus(response.status, body);
  return body;
}

// ─── Shape assertions ─────────────────────────────────────────────────────────
// Deliberately shallow: enough to guarantee a component can render without optional-chaining
// every access, not a reimplementation of the OpenAPI schema. If one of these fires, the contract
// drifted and the fix belongs in backend/openapi.yaml, not here.

/**
 * @param {unknown} value
 * @param {string} what
 * @returns {asserts value is Record<string, unknown>}
 */
function assertObject(value, what) {
  if (typeof value !== "object" || value === null || Array.isArray(value)) {
    throw new ApiError("contract", `Expected ${what} to be an object.`, { detail: value });
  }
}

/**
 * Assert the prediction profile carries everything 10-SERVING §3 calls non-negotiable.
 *
 * Four of these are not cosmetic. 15-SCOPE-AND-LIMITS §11: a prediction travels with its
 * endpoint's test metric, the applicability flag and the disclaimer. A response missing any of
 * them is a contract violation, not something to render with a blank where the caveat should be —
 * a number without its uncertainty is the most misleading thing this system can produce.
 *
 * @param {unknown} body
 * @returns {Prediction}
 */
export function assertPrediction(body) {
  assertObject(body, "the prediction response");

  for (const field of ["canonical_smiles", "model_version"]) {
    if (typeof body[field] !== "string") {
      throw new ApiError("contract", `Prediction is missing "${field}".`, { detail: body });
    }
  }
  for (const block of ["admet", "druglikeness", "applicability"]) {
    assertObject(body[block], `prediction.${block}`);
  }
  // ADR-0010: applicability is per endpoint. The authoritative figure is
  // admet.<endpoint>.applicability; the top-level block is a roll-up for the banner. Accept either,
  // but insist that at least one of them is present — a response with no domain information at all
  // is a contract violation, because a prediction without its caveat is the thing we must not ship.
  const hasRollup = typeof body.applicability.worst_band === "string";
  const hasPerEndpoint = Object.values(body.admet).some(
    (payload) =>
      typeof payload === "object" && payload !== null && typeof payload.applicability === "object",
  );
  if (!hasRollup && !hasPerEndpoint) {
    throw new ApiError(
      "contract",
      "Prediction arrived with no applicability information, at either the endpoint or the summary level.",
      { detail: body },
    );
  }
  if (typeof body.disclaimer !== "string" || body.disclaimer.length === 0) {
    throw new ApiError("contract", "Prediction arrived without its research-use disclaimer.", { detail: body });
  }
  return /** @type {Prediction} */ (body);
}

/**
 * @typedef {object} Prediction
 * @property {string} input_smiles
 * @property {string} canonical_smiles
 * @property {string} inchikey
 * @property {string} model_version
 * @property {Record<string, { value: number, task: string, units?: string, applicability?: { band?: "in" | "edge" | "out", max_tanimoto_to_train?: number, threshold?: number, n_train?: number } } & Record<string, unknown>>} admet
 * @property {{ verdict: string, candidates?: Array<Record<string, unknown>>, model_top1_accuracy?: number }=} feasibility
 * @property {{ qed: number, sascore: number, lipinski_violations: number, mol_wt: number, logp: number, tpsa: number }} druglikeness
 * @property {{ worst_band?: "in" | "edge" | "out", endpoints_out_of_domain?: string[], method?: string }} applicability
 * @property {string} disclaimer
 */

// ─── Endpoints ────────────────────────────────────────────────────────────────

/**
 * Score one molecule.
 *
 * @param {string} smiles
 * @returns {Promise<Prediction>}
 */
export async function predict(smiles) {
  const body = await request("/v1/predict", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ smiles }),
  });
  return assertPrediction(body);
}

/**
 * Submit a batch. Returns a job id; results arrive via {@link getJob}.
 *
 * @param {readonly string[]} smilesList  Up to 10,000 (10-SERVING §3).
 * @returns {Promise<{ id: string, status: string, total: number }>}
 */
export async function predictBatch(smilesList) {
  const body = await request("/v1/predict/batch", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ smiles: smilesList }),
  });
  assertObject(body, "the batch response");
  if (typeof body.id !== "string") {
    throw new ApiError("contract", 'Batch response is missing "id".', { detail: body });
  }
  return /** @type {{ id: string, status: string, total: number }} */ (body);
}

/**
 * @param {string} id
 * @returns {Promise<{ id: string, status: string, total: number, completed: number, error?: string, results?: unknown[] }>}
 */
export async function getJob(id) {
  const body = await request(`/v1/jobs/${encodeURIComponent(id)}`);
  assertObject(body, "the job response");
  if (typeof body.status !== "string") {
    throw new ApiError("contract", 'Job response is missing "status".', { detail: body });
  }
  return /** @type {never} */ (body);
}

/**
 * Available model versions and their cards.
 *
 * @returns {Promise<Array<Record<string, unknown>>>}
 */
export async function getModels() {
  const body = await request("/v1/models");
  if (!Array.isArray(body)) {
    assertObject(body, "the models response");
    if (Array.isArray(body.models)) return body.models;
    throw new ApiError("contract", "Models response is not a list.", { detail: body });
  }
  return body;
}

/**
 * Is the backend up, and can it reach the inference service?
 *
 * Used to show an honest banner instead of letting the first prediction fail. `/readyz` is
 * database-reachable AND inference-responding (10-SERVING §3).
 *
 * @returns {Promise<boolean>}
 */
export async function isReady() {
  try {
    await request("/readyz");
    return true;
  } catch {
    return false;
  }
}

/** Exported for display and for tests that assert no hardcoded origin leaked into a component. */
export const apiBaseUrl = BASE_URL;
