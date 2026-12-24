// Cloudflare Access: every admin request must carry the Access-signed JWT
// (Cf-Access-Jwt-Assertion header, set by Access after you sign in). We verify it ourselves,
// so a request that reaches the Worker without passing Access (e.g. via workers.dev) is refused.
// Config (plain vars, no secrets): ACCESS_TEAM_DOMAIN (e.g. damp-flower-1199.cloudflareaccess.com),
// ACCESS_AUD (the Access application's audience tag), ADMIN_EMAILS (comma list, optional extra allowlist).

const CERT_TTL_MS = 10 * 60 * 1000;
let certCache = { url: '', at: 0, keys: new Map() };

const b64urlBytes = s => {
  const b64 = s.replace(/-/g, '+').replace(/_/g, '/') + '==='.slice((s.length + 3) % 4);
  return Uint8Array.from(atob(b64), c => c.charCodeAt(0));
};
const b64urlJson = s => JSON.parse(new TextDecoder().decode(b64urlBytes(s)));

async function signingKeys(team, fetcher, now) {
  const url = `https://${team}/cdn-cgi/access/certs`;
  if (certCache.url === url && now - certCache.at < CERT_TTL_MS && certCache.keys.size) return certCache.keys;
  const res = await fetcher(url, { cf: { cacheTtl: 300 } });
  if (!res.ok) throw new Error('access certs unavailable');
  const body = await res.json();
  const keys = new Map();
  for (const jwk of body.keys || []) {
    if (jwk.kty !== 'RSA' || !jwk.kid) continue;
    keys.set(jwk.kid, await crypto.subtle.importKey('jwk', { kty: 'RSA', n: jwk.n, e: jwk.e, alg: 'RS256', ext: true },
      { name: 'RSASSA-PKCS1-v1_5', hash: 'SHA-256' }, false, ['verify']));
  }
  certCache = { url, at: now, keys };
  return keys;
}

export function accessConfigured(env) {
  return /^[a-z0-9-]+\.cloudflareaccess\.com$/.test(String(env.ACCESS_TEAM_DOMAIN || '')) && /^[a-f0-9]{64}$/.test(String(env.ACCESS_AUD || ''));
}

// Returns {email, sub} for a valid Access identity, or null. Never throws on bad input.
export async function verifyAccess(request, env, { fetcher = fetch, now = Date.now() } = {}) {
  if (!accessConfigured(env)) return null;
  const token = request.headers.get('cf-access-jwt-assertion') || '';
  const parts = token.split('.');
  if (parts.length !== 3 || token.length > 8192) return null;
  try {
    const header = b64urlJson(parts[0]), payload = b64urlJson(parts[1]);
    if (header.alg !== 'RS256' || typeof header.kid !== 'string') return null;
    const keys = await signingKeys(env.ACCESS_TEAM_DOMAIN, fetcher, now);
    const key = keys.get(header.kid);
    if (!key) return null;
    const ok = await crypto.subtle.verify('RSASSA-PKCS1-v1_5', key, b64urlBytes(parts[2]), new TextEncoder().encode(parts[0] + '.' + parts[1]));
    if (!ok) return null;
    const sec = Math.floor(now / 1000);
    const aud = Array.isArray(payload.aud) ? payload.aud : [payload.aud];
    if (!aud.includes(env.ACCESS_AUD) || payload.iss !== `https://${env.ACCESS_TEAM_DOMAIN}`) return null;
    if (!Number.isFinite(payload.exp) || payload.exp < sec - 30 || (Number.isFinite(payload.nbf) && payload.nbf > sec + 30)) return null;
    const email = typeof payload.email === 'string' ? payload.email.toLowerCase() : '';
    if (!email) return null; // service tokens are not admins
    const allow = String(env.ADMIN_EMAILS || '').toLowerCase().split(',').map(s => s.trim()).filter(Boolean);
    if (allow.length && !allow.includes(email)) return null;
    return { email, sub: String(payload.sub || '') };
  } catch {
    return null;
  }
}

export function resetAccessCache() { certCache = { url: '', at: 0, keys: new Map() }; }
