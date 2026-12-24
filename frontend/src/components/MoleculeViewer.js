"use client";

import { useEffect, useRef, useState } from "react";

/**
 * Draws a molecule from a SMILES string, in the browser, with RDKit.js.
 *
 * This is the *only* sanctioned use of RDKit.js in the project (CLAUDE.md stack table: "RDKit.js,
 * browser-side drawing only"). It renders a picture and nothing else. Canonical SMILES, QED,
 * SAscore and the descriptors all arrive from the API, computed by full RDKit in Python, because
 * RDKit.js is a deliberate subset and a value that disagrees between the browser and the model is
 * a bug class worth designing out entirely (ADR-0009).
 *
 * Fails soft: if the WASM module will not load, the SMILES is shown as text.
 */

/** Module-level so the ~30 MB WASM module is instantiated once per page load, not per render. */
let rdkitPromise = null;

function loadRDKit() {
  if (rdkitPromise) return rdkitPromise;

  rdkitPromise = new Promise((resolve, reject) => {
    if (typeof window === "undefined") {
      reject(new Error("RDKit.js is browser-only"));
      return;
    }
    if (window.RDKit) {
      resolve(window.RDKit);
      return;
    }

    const existing = document.getElementById("rdkit-script");
    const script = existing ?? document.createElement("script");

    const init = () => {
      window
        .initRDKitModule()
        .then((rdkit) => {
          window.RDKit = rdkit;
          resolve(rdkit);
        })
        .catch(reject);
    };

    if (existing) {
      init();
    } else {
      script.id = "rdkit-script";
      script.src = "/RDKit_minimal.js";
      script.async = true;
      script.onload = init;
      script.onerror = () => reject(new Error("Could not load /RDKit_minimal.js"));
      document.head.appendChild(script);
    }
  }).catch((cause) => {
    rdkitPromise = null; // allow a retry on the next mount
    throw cause;
  });

  return rdkitPromise;
}

/**
 * @param {object} props
 * @param {string} props.smiles
 * @param {number} [props.width]
 * @param {number} [props.height]
 */
export default function MoleculeViewer({ smiles, width = 420, height = 260 }) {
  const hostRef = useRef(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let cancelled = false;
    if (!smiles) return undefined;

    loadRDKit()
      .then((rdkit) => {
        if (cancelled || !hostRef.current) return;
        const mol = rdkit.get_mol(smiles);
        try {
          if (!mol || !mol.is_valid()) {
            setFailed(true);
            return;
          }
          hostRef.current.innerHTML = mol.get_svg(width, height);
          setFailed(false);
        } finally {
          mol?.delete(); // WASM memory is not garbage-collected for us
        }
      })
      .catch(() => {
        if (!cancelled) setFailed(true);
      });

    return () => {
      cancelled = true;
    };
  }, [smiles, width, height]);

  if (failed) {
    return (
      <div className="card small muted" style={{ wordBreak: "break-all" }}>
        <p style={{ marginTop: 0 }}>Structure could not be drawn in the browser.</p>
        <code>{smiles}</code>
      </div>
    );
  }

  return (
    <div
      ref={hostRef}
      role="img"
      aria-label={`Structure of ${smiles}`}
      style={{
        minHeight: height,
        display: "grid",
        placeItems: "center",
        background: "var(--surface)",
        border: "1px solid var(--border)",
        borderRadius: "var(--radius)",
      }}
    />
  );
}
