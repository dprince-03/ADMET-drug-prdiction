import { describe, expect, it } from "vitest";
import { ApiError, assertPrediction } from "@/lib/api";
import { ENDPOINTS, STAGES, endpointMeta, groupByStage } from "@/lib/endpoints";

/**
 * A minimal valid response, taken from the worked example in 10-SERVING §3.
 *
 * @param {Record<string, unknown>} [overrides]
 */
function validPrediction(overrides = {}) {
  return {
    input_smiles: "CC(=O)OC1=CC=CC=C1C(=O)O",
    canonical_smiles: "CC(=O)Oc1ccccc1C(=O)O",
    inchikey: "BSYNRYMUTXBXSQ-UHFFFAOYSA-N",
    model_version: "v1.0.0",
    admet: {
      BBB_Martins: {
        value: 0.83,
        task: "classification",
        test_auroc: 0.897,
        applicability: { max_tanimoto_to_train: 0.78, band: "in", threshold: 0.34, n_train: 1580 },
      },
    },
    druglikeness: { qed: 0.55, sascore: 1.42, lipinski_violations: 0, mol_wt: 180.16, logp: 1.31, tpsa: 63.6 },
    applicability: { worst_band: "in", endpoints_out_of_domain: [], method: "max Tanimoto, ECFP4" },
    disclaimer: "Research use only. Not clinical guidance.",
    ...overrides,
  };
}

describe("assertPrediction", () => {
  it("accepts a response matching the documented contract", () => {
    expect(() => assertPrediction(validPrediction())).not.toThrow();
  });

  // 15-SCOPE-AND-LIMITS §11 — the standing rule. These three travel with every prediction, so a
  // response missing one is a contract violation rather than something to render with a gap where
  // the caveat belongs.
  it("rejects a response with no disclaimer", () => {
    const body = validPrediction();
    delete body.disclaimer;
    expect(() => assertPrediction(body)).toThrow(ApiError);
  });

  // ADR-0010: either level satisfies the contract, but having neither does not.
  it("accepts per-endpoint applicability with no top-level roll-up", () => {
    expect(() => assertPrediction(validPrediction({ applicability: {} }))).not.toThrow();
  });

  it("accepts a top-level roll-up with no per-endpoint blocks", () => {
    const body = validPrediction({
      admet: { BBB_Martins: { value: 0.83, task: "classification", test_auroc: 0.897 } },
      applicability: { worst_band: "out", endpoints_out_of_domain: ["BBB_Martins"] },
    });
    expect(() => assertPrediction(body)).not.toThrow();
  });

  it("rejects a response with no applicability information at either level", () => {
    const body = validPrediction({
      admet: { BBB_Martins: { value: 0.83, task: "classification", test_auroc: 0.897 } },
      applicability: {},
    });
    expect(() => assertPrediction(body)).toThrow(/applicability/);
  });

  it("rejects a response with no model version", () => {
    const body = validPrediction();
    delete body.model_version;
    expect(() => assertPrediction(body)).toThrow(/model_version/);
  });

  it("rejects a non-object body", () => {
    for (const bad of [null, "ok", 42, []]) {
      expect(() => assertPrediction(bad)).toThrow(ApiError);
    }
  });

  it("tags contract failures so the UI can distinguish them from bad input", () => {
    try {
      assertPrediction({});
      throw new Error("should have thrown");
    } catch (error) {
      expect(error).toBeInstanceOf(ApiError);
      expect(error.kind).toBe("contract");
    }
  });
});

describe("endpoint metadata", () => {
  it("covers all 22 TDC endpoints", () => {
    expect(ENDPOINTS).toHaveLength(22);
  });

  // 04-DATA §3: 9 regression, 13 classification.
  it("splits 9 regression / 13 classification", () => {
    const counts = ENDPOINTS.reduce((acc, e) => ({ ...acc, [e.task]: (acc[e.task] ?? 0) + 1 }), {});
    expect(counts).toEqual({ regression: 9, classification: 13 });
  });

  // 06-EVALUATION §2: the metric is fixed per dataset and is not a choice.
  it("assigns each endpoint one of the four sanctioned metrics", () => {
    const allowed = new Set(["MAE", "Spearman", "AUROC", "AUPRC"]);
    for (const e of ENDPOINTS) expect(allowed.has(e.metric)).toBe(true);
  });

  it("never uses accuracy as a metric", () => {
    // Several endpoints are imbalanced enough that a constant predictor scores well.
    for (const e of ENDPOINTS) expect(e.metric.toLowerCase()).not.toBe("accuracy");
  });

  it("uses unique TDC keys", () => {
    expect(new Set(ENDPOINTS.map((e) => e.key)).size).toBe(ENDPOINTS.length);
  });

  it("places every endpoint in a known ADMET stage", () => {
    for (const e of ENDPOINTS) expect(STAGES).toContain(e.stage);
  });

  it("falls back rather than throwing on an endpoint it does not know", () => {
    const meta = endpointMeta("Some_Future_Endpoint");
    expect(meta.key).toBe("Some_Future_Endpoint");
    expect(meta.label).toBe("Some_Future_Endpoint");
  });
});

describe("groupByStage", () => {
  it("returns only stages that are present, in pharmacological order", () => {
    const groups = groupByStage(["DILI", "Caco2_Wang", "BBB_Martins"]);
    expect(groups.map((g) => g.stage)).toEqual(["Absorption", "Distribution", "Toxicity"]);
  });

  it("ignores unknown keys", () => {
    expect(groupByStage(["Not_An_Endpoint"])).toEqual([]);
  });
});
