// The trust anchor travels with the reviewed release, never with the registry response.
import { readFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';
import { canonicalBytes, digest } from '../worker/onboarding/identity.js';

export async function verifyRegistry(doc, pin, prior) {
  const p = doc?.payload, sig = doc?.signature, key = pin?.jwk;
  if (key?.kty !== 'OKP' || key.crv !== 'Ed25519' || key.d !== undefined ||
      !/^[A-Za-z0-9_-]{43}$/.test(key.x) || pin.alg !== 'Ed25519' ||
      pin.kid !== (await digest({kty:key.kty,crv:key.crv,x:key.x})).slice(0,16) ||
      sig?.alg !== 'Ed25519' || sig.kid !== pin.kid || !/^[A-Za-z0-9_-]{86}$/.test(sig.value))
    throw Error('missing or untrusted registry signature');
  const signature = Buffer.from(sig.value, 'base64url');
  const publicKey = await crypto.subtle.importKey('jwk', key, 'Ed25519', false, ['verify']);
  if (signature.toString('base64url') !== sig.value ||
      !await crypto.subtle.verify('Ed25519',publicKey,signature,canonicalBytes(p)))
    throw Error('registry signature mismatch');
  if (p.schema !== 'stockwatch-company-registry/v1' || !Number.isSafeInteger(p.generation) ||
      !Number.isSafeInteger(prior?.generation) || p.generation < prior.generation ||
      prior.baseline?.count !== 521 || !/^[0-9a-f]{64}$/.test(prior.baseline.digest) ||
      await digest(p.baseline) !== await digest(prior.baseline) ||
      !/^[0-9a-f]{64}$/.test(p.registryDigest) || !Array.isArray(p.added) ||
      new Set(p.added.map(c=>c.id)).size !== p.added.length ||
      p.added.some(c => !['listed','unlisted'].includes(c.kind) || !['enabled','paused'].includes(c.status) ||
        !c.id || !c.name || !Number.isSafeInteger(c.admittedGeneration) ||
        c.admittedGeneration < 1 || c.admittedGeneration > p.generation))
    throw Error('registry generation, baseline or identity mismatch');
  const rev=p.listingRevision;
  if (rev !== undefined && (rev?.id !== 'EIOF-ELLOS-1' ||
      !Number.isSafeInteger(rev.generation) || rev.generation < 1 || rev.generation > p.generation ||
      await digest(rev.rows) !== 'c84f5202e3301cae1073f069ee0eec0a3eb96066094d53ee64846d76da169e8d' ||
      (!prior.listingRevision && rev.generation <= prior.generation)))
    throw Error('unreviewed listing revision');
  if (prior.listingRevision && (!rev || await digest(rev) !== await digest(prior.listingRevision)))
    throw Error('listing revision changed or missing');
  const payloadHash = await digest(p);
  if (p.generation === prior.generation && (await digest(p.added) !== await digest(prior.added) ||
      (prior.payloadHash && prior.payloadHash !== payloadHash)))
    throw Error('registry content changed at same generation');
  return {kid:pin.kid, generation:p.generation, payloadHash};
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  try {
    const {doc,prior} = JSON.parse(readFileSync(0,'utf8'));
    const pin = JSON.parse(readFileSync(new URL('./onboarding_registry_public.json',import.meta.url),'utf8'));
    console.log(JSON.stringify(await verifyRegistry(doc,pin,prior)));
  } catch {
    console.error('Registry not verified. Retaining the last accepted directory.');
    process.exitCode=1;
  }
}
