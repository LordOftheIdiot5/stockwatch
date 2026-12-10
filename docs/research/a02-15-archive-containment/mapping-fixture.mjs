export function old(d,out){
  for (const f of [...(d.sec?.companies || []), ...(d.fund?.companies || [])]) for (const id of f.listingIds) { const u = out.get(id); if (u && !u.fund) u.fund = f; }
return out;
}
export function proposed(d,out){
  // Global ESEF amount hold: never consume cached European records or embedded financial fields.
  for (const u of out.values()) { delete u.fund; u.fundamentalsAvailable = false; }
  for (const f of (Array.isArray(d.sec?.companies) ? d.sec.companies : [])) {
    if (!Array.isArray(f?.listingIds) || !f.metrics || typeof f.metrics !== "object") continue;
    for (const id of f.listingIds) { const u = out.get(id); if (u && !u.fund) { u.fund = f; u.fundamentalsAvailable = true; } }
  }
return out;
}
