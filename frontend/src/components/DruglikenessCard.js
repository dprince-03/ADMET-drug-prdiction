/**
 * QED, Lipinski, SAscore and physicochemical context.
 *
 * Every value here is **computed by RDKit, not predicted** (CLAUDE.md §1, 03-ARCHITECTURE §5).
 * Saying so on the page is not pedantry: the project this one replaces trained a network to
 * reproduce exactly these quantities from exactly this input, scored beautifully, and meant
 * nothing. The distinction between a measurement, a computation and a prediction is the whole
 * subject, so the interface draws it explicitly.
 */

/**
 * @param {object} props
 * @param {{ qed: number, sascore: number, lipinski_violations: number, mol_wt: number, logp: number, tpsa: number }} props.druglikeness
 */
export default function DruglikenessCard({ druglikeness: d }) {
  const rows = [
    { label: "QED", value: d.qed?.toFixed(2), hint: "Quantitative estimate of drug-likeness, 0–1" },
    { label: "SAscore", value: d.sascore?.toFixed(2), hint: "Synthetic accessibility, 1 (easy) – 10 (hard)" },
    {
      label: "Lipinski violations",
      value: String(d.lipinski_violations ?? "—"),
      hint: "Rule-of-five breaches, 0–4",
    },
    { label: "Molecular weight", value: d.mol_wt?.toFixed(2), hint: "g/mol" },
    { label: "LogP", value: d.logp?.toFixed(2), hint: "Calculated partition coefficient" },
    { label: "TPSA", value: d.tpsa?.toFixed(1), hint: "Topological polar surface area, Å²" },
  ];

  return (
    <div className="card">
      <h3 style={{ marginTop: 0, fontSize: "0.95rem" }}>Drug-likeness</h3>
      <table>
        <tbody>
          {rows.map((row) => (
            <tr key={row.label}>
              <th scope="row" style={{ fontWeight: 400, textTransform: "none", color: "var(--text)" }}>
                {row.label}
                <br />
                <span className="small muted">{row.hint}</span>
              </th>
              <td className="num">{row.value ?? "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="small muted" style={{ marginBottom: 0, marginTop: "0.8rem" }}>
        Computed directly from the structure with RDKit — these are deterministic values, not model
        predictions, and they carry no error bar because they have no error.
      </p>
    </div>
  );
}
