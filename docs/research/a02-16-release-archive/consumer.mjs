export function applyHeldAnnualFigures(rows, sec) {
  // Global ESEF hold: only the separately sourced SEC projection is eligible.
  // Display guard only; not authentication or valuation approval.
  const byId = new Map(rows.map(u => [u.id, u]));
  for (const u of rows) { delete u.fund; u.fundamentalsAvailable = false; }
  if (sec?.schemaVersion !== 1 || sec?.dataset !== "sec-annual-fundamentals" || !Array.isArray(sec.companies)) return rows;
  const claims = new Map(), ambiguous = new Set();
  for (const f of sec.companies) {
    if (f?.identityMatch !== "sec_issuer_listing" || !/^[0-9]{10}$/.test(f.issuerCik || "") ||
        !Array.isArray(f.listingIds) || !f.listingIds.length || !f.metrics || typeof f.metrics !== "object" || Array.isArray(f.metrics) ||
        !/^[A-Z]{3}$/.test(f.currency || "") || !/^\d{4}-\d{2}-\d{2}$/.test(f.periodEnd || "") ||
        !Array.isArray(f.filings) || !f.filings.length || !f.filings.every(x => typeof x?.url === "string" && x.url.startsWith("https://www.sec.gov/Archives/edgar/data/")) ||
        !Object.keys(f.metrics).length || !Object.values(f.metrics).every(v => (typeof v === "string" && v.trim() !== "" || typeof v === "number") && Number.isFinite(Number(v)))) continue;
    for (const id of f.listingIds) {
      if (!byId.has(id)) continue;
      if (claims.has(id)) ambiguous.add(id);
      else claims.set(id, f);
    }
  }
  for (const [id, f] of claims) if (!ambiguous.has(id)) {
    const u = byId.get(id); u.fund = { ...f, kind: "sec" }; u.fundamentalsAvailable = true;
  }
  return rows;
}
