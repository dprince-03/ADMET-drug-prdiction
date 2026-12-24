/**
 * Copy the RDKit.js WASM runtime into public/ so the browser can load it from our own origin.
 *
 * RDKit.js is used for ONE thing (CLAUDE.md, ADR-0009): drawing the structure in the browser.
 * It never computes an authoritative value — QED, SAscore, descriptors and canonical SMILES all
 * come from full RDKit in Python, because RDKit.js is a deliberate subset and "the number differs
 * between the browser and the model" is a bug class worth designing out.
 *
 * Runs on postinstall. Non-fatal: a missing viewer degrades to a text SMILES, it does not break
 * the build.
 */
import { copyFile, mkdir } from "node:fs/promises";
import { existsSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const root = dirname(dirname(fileURLToPath(import.meta.url)));
const from = join(root, "node_modules", "@rdkit", "rdkit", "dist");
const to = join(root, "public");

const FILES = ["RDKit_minimal.js", "RDKit_minimal.wasm"];

if (!existsSync(from)) {
  console.warn("[copy-rdkit] @rdkit/rdkit not installed yet — skipping.");
  process.exit(0);
}

await mkdir(to, { recursive: true });
for (const file of FILES) {
  const src = join(from, file);
  if (!existsSync(src)) {
    console.warn(`[copy-rdkit] ${file} not found in the package — skipping.`);
    continue;
  }
  await copyFile(src, join(to, file));
  console.log(`[copy-rdkit] public/${file}`);
}
