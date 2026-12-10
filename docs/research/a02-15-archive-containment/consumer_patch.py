"""Exact-base proposal only. Return patched text; never writes production files."""
import hashlib
BASE='1c2b0c510fb6860c7334b7b785b1d5dd4244645d'
OLD='  for (const f of [...(d.sec?.companies || []), ...(d.fund?.companies || [])]) for (const id of f.listingIds) { const u = out.get(id); if (u && !u.fund) u.fund = f; }'
NEW='''  // Global ESEF amount hold: never consume cached European records or embedded financial fields.
  for (const u of out.values()) { delete u.fund; u.fundamentalsAvailable = false; }
  for (const f of (Array.isArray(d.sec?.companies) ? d.sec.companies : [])) {
    if (!Array.isArray(f?.listingIds) || !f.metrics || typeof f.metrics !== "object") continue;
    for (const id of f.listingIds) { const u = out.get(id); if (u && !u.fund) { u.fund = f; u.fundamentalsAvailable = true; } }
  }'''
def patch(raw):
    blob=hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()
    if blob!=BASE:raise ValueError('unexpected base blob')
    text=raw.decode()
    if text.count(OLD)!=1:raise ValueError('ambiguous consumer boundary')
    return text.replace(OLD,NEW).encode()
