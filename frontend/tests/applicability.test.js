import { describe, expect, it } from "vitest";
import { BAND_LABEL, bandFor, describeBand, summariseApplicability } from "@/lib/applicability";

/**
 * ADR-0010. Each endpoint has its own training fold and its own calibrated threshold, so the band
 * is per endpoint and the banner shows the worst of them.
 */

/** @param {Record<string, unknown>} endpoints */
function predictionWith(endpoints, rollup) {
  return { admet: endpoints, ...(rollup ? { applicability: rollup } : {}) };
}

describe("bandFor", () => {
  it("bands below the endpoint's own threshold as out", () => {
    expect(bandFor(0.2, 0.34)).toBe("out");
  });

  it("bands between 1x and 2x the threshold as edge", () => {
    expect(bandFor(0.4, 0.34)).toBe("edge");
    expect(bandFor(0.67, 0.34)).toBe("edge");
  });

  it("bands at or above 2x the threshold as in", () => {
    expect(bandFor(0.68, 0.34)).toBe("in");
    expect(bandFor(0.95, 0.34)).toBe("in");
  });

  // The whole point of ADR-0010: the same similarity lands differently per endpoint, because a
  // 475-compound training set and a 13,130-compound one do not share a cutoff.
  it("gives different bands for the same similarity under different thresholds", () => {
    expect(bandFor(0.3, 0.42)).toBe("out");
    expect(bandFor(0.3, 0.14)).toBe("in");
  });
});

describe("describeBand", () => {
  it("never calls an in-domain prediction reliable, validated or confident", () => {
    const { title, body } = describeBand("in");
    const copy = `${title} ${body}`.toLowerCase();
    for (const word of ["reliable", "validated", "confident", "accurate", "trustworthy"]) {
      expect(copy).not.toContain(word);
    }
  });

  it("renders a banner in all three bands, including in", () => {
    for (const level of ["in", "edge", "out"]) {
      expect(describeBand(level).title.length).toBeGreaterThan(0);
    }
  });

  it("escalates tone only for out of domain", () => {
    expect(describeBand("in").tone).toBe("none");
    expect(describeBand("edge").tone).toBe("warn");
    expect(describeBand("out").tone).toBe("danger");
  });

  it("never tells the reader the prediction is wrong, only that it is unsupported", () => {
    const copy = describeBand("out", { nOut: 2, endpoints: ["DILI", "hERG"] }).body.toLowerCase();
    expect(copy).toContain("may be");
    expect(copy).not.toContain("is wrong");
  });

  it("names the affected endpoints and counts the overflow", () => {
    const band = describeBand("out", { nOut: 5, endpoints: ["DILI", "hERG", "AMES", "BBB_Martins", "LD50_Zhu"] });
    expect(band.body).toContain("DILI");
    expect(band.body).toContain("and 2 more");
    expect(band.title).toContain("5 endpoints");
  });
});

describe("summariseApplicability", () => {
  it("takes the worst band across endpoints, not the average", () => {
    const result = summariseApplicability(
      predictionWith({
        CYP2D6_Veith: { applicability: { band: "in" } },
        Solubility_AqSolDB: { applicability: { band: "in" } },
        DILI: { applicability: { band: "out" } },
      }),
    );
    expect(result.band.level).toBe("out");
    expect(result.outOfDomain).toEqual(["DILI"]);
  });

  it("prefers the server's band over re-deriving it", () => {
    // Numbers say "in"; the server says "out". The server's threshold rule is authoritative.
    const result = summariseApplicability(
      predictionWith({ DILI: { applicability: { band: "out", max_tanimoto_to_train: 0.9, threshold: 0.1 } } }),
    );
    expect(result.band.level).toBe("out");
  });

  it("derives a band when only the raw numbers are present", () => {
    const result = summariseApplicability(
      predictionWith({ DILI: { applicability: { max_tanimoto_to_train: 0.2, threshold: 0.34 } } }),
    );
    expect(result.band.level).toBe("out");
  });

  it("falls back to the top-level roll-up when no endpoint carries a block", () => {
    const result = summariseApplicability(
      predictionWith({ DILI: { value: 0.4 } }, { worst_band: "edge", endpoints_out_of_domain: [] }),
    );
    expect(result.band.level).toBe("edge");
  });

  it("returns null when there is no applicability information at all", () => {
    expect(summariseApplicability(predictionWith({ DILI: { value: 0.4 } }))).toBeNull();
    expect(summariseApplicability({})).toBeNull();
    expect(summariseApplicability(undefined)).toBeNull();
  });

  it("labels every band", () => {
    expect(Object.keys(BAND_LABEL).sort()).toEqual(["edge", "in", "out"]);
  });
});
