/**
 * Static metadata for the 22 TDC ADMET endpoints.
 *
 * Source: docs/04-DATA.md §3 (sizes, stage, task) and docs/06-EVALUATION.md §2 (metric).
 * This is display metadata only — labels, units, grouping. The *values* and the *test metrics*
 * always come from the API response, never from here, because they change with every model
 * release and this file does not.
 *
 * `nTrain` is carried for one reason: 15-SCOPE-AND-LIMITS §7. DILI learned from 475 compounds and
 * CYP2D6 from 13,130, and the interface must never present those as equally trustworthy.
 */

/** @typedef {"regression" | "classification"} Task */
/** @typedef {"MAE" | "Spearman" | "AUROC" | "AUPRC"} Metric */

/**
 * @typedef {object} EndpointMeta
 * @property {string}  key      TDC identifier, verbatim (08-REPO-STRUCTURE naming conventions).
 * @property {string}  label    Human-readable name.
 * @property {string}  stage    Absorption | Distribution | Metabolism | Excretion | Toxicity.
 * @property {Task}    task
 * @property {Metric}  metric
 * @property {"lower" | "higher"} better  Direction of the metric, for rendering.
 * @property {string=} units    Only meaningful for regression.
 * @property {number}  nTrain   Published compound count.
 * @property {string}  meaning  One line, from docs/04-DATA.md §3.
 */

/** @type {readonly EndpointMeta[]} */
export const ENDPOINTS = Object.freeze([
  // ─── Absorption ─────────────────────────────────────────────────────────────
  { key: "Caco2_Wang", label: "Caco-2 permeability", stage: "Absorption", task: "regression", metric: "MAE", better: "lower", units: "log cm/s", nTrain: 906,
    meaning: "Permeability across an intestinal cell monolayer; a proxy for oral absorption." },
  { key: "HIA_Hou", label: "Human intestinal absorption", stage: "Absorption", task: "classification", metric: "AUROC", better: "higher", nTrain: 578,
    meaning: "Whether the compound is absorbed from the gut." },
  { key: "Pgp_Broccatelli", label: "P-glycoprotein substrate", stage: "Absorption", task: "classification", metric: "AUROC", better: "higher", nTrain: 1212,
    meaning: "Whether the P-gp pump ejects the molecule from cells." },
  { key: "Bioavailability_Ma", label: "Oral bioavailability", stage: "Absorption", task: "classification", metric: "AUROC", better: "higher", nTrain: 640,
    meaning: "Fraction reaching systemic circulation after an oral dose." },
  { key: "Lipophilicity_AstraZeneca", label: "Lipophilicity (logD 7.4)", stage: "Absorption", task: "regression", metric: "MAE", better: "lower", units: "logD", nTrain: 4200,
    meaning: "Measured logD at pH 7.4 — measured, not the computed LogP." },
  { key: "Solubility_AqSolDB", label: "Aqueous solubility", stage: "Absorption", task: "regression", metric: "MAE", better: "lower", units: "log mol/L", nTrain: 9982,
    meaning: "Aqueous solubility from AqSolDB." },

  // ─── Distribution ───────────────────────────────────────────────────────────
  { key: "BBB_Martins", label: "Blood–brain barrier", stage: "Distribution", task: "classification", metric: "AUROC", better: "higher", nTrain: 1975,
    meaning: "Penetration of the blood–brain barrier." },
  { key: "PPBR_AZ", label: "Plasma protein binding", stage: "Distribution", task: "regression", metric: "MAE", better: "lower", units: "%", nTrain: 1797,
    meaning: "Plasma protein binding rate; bound drug is inactive." },
  { key: "VDss_Lombardo", label: "Volume of distribution", stage: "Distribution", task: "regression", metric: "Spearman", better: "higher", units: "L/kg", nTrain: 1130,
    meaning: "Volume of distribution at steady state; how widely the drug spreads into tissue." },

  // ─── Metabolism ─────────────────────────────────────────────────────────────
  { key: "CYP2C9_Veith", label: "CYP2C9 inhibition", stage: "Metabolism", task: "classification", metric: "AUPRC", better: "higher", nTrain: 12092,
    meaning: "Inhibition of CYP2C9; a main source of drug–drug interactions." },
  { key: "CYP2D6_Veith", label: "CYP2D6 inhibition", stage: "Metabolism", task: "classification", metric: "AUPRC", better: "higher", nTrain: 13130,
    meaning: "Inhibition of CYP2D6." },
  { key: "CYP3A4_Veith", label: "CYP3A4 inhibition", stage: "Metabolism", task: "classification", metric: "AUPRC", better: "higher", nTrain: 12328,
    meaning: "Inhibition of CYP3A4." },
  { key: "CYP2C9_Substrate_CarbonMangels", label: "CYP2C9 substrate", stage: "Metabolism", task: "classification", metric: "AUPRC", better: "higher", nTrain: 666,
    meaning: "Whether CYP2C9 metabolises the molecule." },
  { key: "CYP2D6_Substrate_CarbonMangels", label: "CYP2D6 substrate", stage: "Metabolism", task: "classification", metric: "AUPRC", better: "higher", nTrain: 664,
    meaning: "Whether CYP2D6 metabolises the molecule." },
  { key: "CYP3A4_Substrate_CarbonMangels", label: "CYP3A4 substrate", stage: "Metabolism", task: "classification", metric: "AUROC", better: "higher", nTrain: 667,
    meaning: "Whether CYP3A4 metabolises the molecule." },

  // ─── Excretion ──────────────────────────────────────────────────────────────
  { key: "Half_Life_Obach", label: "Half-life", stage: "Excretion", task: "regression", metric: "Spearman", better: "higher", units: "h", nTrain: 667,
    meaning: "Elimination half-life in humans." },
  { key: "Clearance_Hepatocyte_AZ", label: "Clearance (hepatocyte)", stage: "Excretion", task: "regression", metric: "Spearman", better: "higher", units: "µL/min/10⁶ cells", nTrain: 1020,
    meaning: "Rate of removal, measured in hepatocytes." },
  { key: "Clearance_Microsome_AZ", label: "Clearance (microsome)", stage: "Excretion", task: "regression", metric: "Spearman", better: "higher", units: "mL/min/g", nTrain: 1102,
    meaning: "Rate of removal, measured in liver microsomes." },

  // ─── Toxicity ───────────────────────────────────────────────────────────────
  { key: "LD50_Zhu", label: "Acute toxicity (LD50)", stage: "Toxicity", task: "regression", metric: "MAE", better: "lower", units: "log(1/(mol/kg))", nTrain: 7385,
    meaning: "The dose lethal to 50% of a test population." },
  { key: "hERG", label: "hERG blockade", stage: "Toxicity", task: "classification", metric: "AUROC", better: "higher", nTrain: 648,
    meaning: "Blockade of the hERG cardiac potassium channel; a cause of fatal arrhythmia." },
  { key: "AMES", label: "Ames mutagenicity", stage: "Toxicity", task: "classification", metric: "AUROC", better: "higher", nTrain: 7255,
    meaning: "Mutagenicity in the Ames bacterial assay." },
  { key: "DILI", label: "Drug-induced liver injury", stage: "Toxicity", task: "classification", metric: "AUROC", better: "higher", nTrain: 475,
    meaning: "Drug-induced liver injury." },
]);

/** The five ADMET stages, in pharmacological order — the order the table renders in. */
export const STAGES = Object.freeze([
  "Absorption",
  "Distribution",
  "Metabolism",
  "Excretion",
  "Toxicity",
]);

/** @type {Readonly<Record<string, EndpointMeta>>} */
const BY_KEY = Object.freeze(Object.fromEntries(ENDPOINTS.map((e) => [e.key, e])));

/**
 * Look up an endpoint's display metadata.
 *
 * Returns a usable fallback rather than throwing: a model release may add an endpoint before this
 * file knows about it (a MAJOR bump per 14-MODEL-ARTIFACTS §5), and an unknown key should render
 * as an unstyled row, not take the page down.
 *
 * @param {string} key
 * @returns {EndpointMeta}
 */
export function endpointMeta(key) {
  return (
    BY_KEY[key] ?? {
      key,
      label: key,
      stage: "Toxicity",
      task: "regression",
      metric: "MAE",
      better: "lower",
      nTrain: 0,
      meaning: "Unrecognised endpoint — this build predates the model release.",
    }
  );
}

/**
 * Group endpoint keys from a prediction response by ADMET stage, preserving ENDPOINTS order.
 *
 * @param {readonly string[]} keys
 * @returns {Array<{ stage: string, keys: string[] }>}
 */
export function groupByStage(keys) {
  const present = new Set(keys);
  return STAGES.map((stage) => ({
    stage,
    keys: ENDPOINTS.filter((e) => e.stage === stage && present.has(e.key)).map((e) => e.key),
  })).filter((group) => group.keys.length > 0);
}
