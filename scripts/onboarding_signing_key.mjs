// Create the Ed25519 key that signs the public company registry (/api/registry).
// Usage: node scripts/onboarding_signing_key.mjs <output-file outside the repository>
// Writes the PRIVATE key (JWK JSON) to that file with owner-only permissions and prints only
// the public key. Then: npx wrangler secret put REGISTRY_SIGNING_KEY < <output-file>
// and delete the file. The private key is never printed or committed.
import { writeFileSync, existsSync } from 'node:fs';
import { resolve, relative } from 'node:path';

const out = process.argv[2];
if (!out) { console.error('usage: node scripts/onboarding_signing_key.mjs <output-file>'); process.exit(2); }
const path = resolve(out), repo = resolve(new URL('..', import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, '$1'));
if (!relative(repo, path).startsWith('..')) { console.error('refusing to write the private key inside the repository'); process.exit(2); }
if (existsSync(path)) { console.error('refusing to overwrite ' + path); process.exit(2); }
const pair = await crypto.subtle.generateKey({ name: 'Ed25519' }, true, ['sign', 'verify']);
const priv = await crypto.subtle.exportKey('jwk', pair.privateKey);
writeFileSync(path, JSON.stringify(priv), { mode: 0o600, flag: 'wx' });
console.log(JSON.stringify({ wrotePrivateKeyTo: path, publicJwk: { kty: 'OKP', crv: 'Ed25519', x: priv.x } }, null, 1));
