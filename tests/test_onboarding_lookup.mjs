// ISIN lookup for the admin form, replayed against real OpenFIGI answers recorded 13 Dec 2026
// (tests/fixtures/openfigi-lookup.json). No network.
import assert from 'node:assert/strict';
import test from 'node:test';
import { readFileSync } from 'node:fs';
import { lookupIsin, candidateMics, readAnswer, readName, exchangeTicker, buildJobs, OPENFIGI_URL } from '../worker/onboarding/lookup.js';

const REC = JSON.parse(readFileSync(new URL('./fixtures/openfigi-lookup.json', import.meta.url), 'utf8'));
const pick = isin => { const o = readAnswer(isin, REC[isin]); return { name: o.name, country: o.country, listings: o.listings.map(l => l.mic + ':' + l.symbol) }; };

test('home listing, venue and exchange ticker from the recorded answers', () => {
  assert.deepEqual(pick('SE0030361606'), { name: 'Linjemontage I Grastorp AB', country: 'SE', listings: ['XSTO:LMGAB'] });
  assert.deepEqual(pick('SE0014428447').listings, ['FNSE:ESGRB'], 'First North, not the main market; the SEK line on NGM is dropped');
  assert.deepEqual(pick('SE0000106205'), { name: 'Peab AB', country: 'SE', listings: ['XSTO:PEAB B'] }, 'class share gets its space; NGM trading line dropped');
  assert.deepEqual(pick('NO0010816473').listings, ['NOTC:APRILA']);
  assert.deepEqual(pick('US67066G1040'), { name: 'Nvidia Corp', country: 'US', listings: ['XNAS:NVDA'] }, 'US: listing market from the exchange code');
  assert.deepEqual(pick('TW0002330008').listings, ['XTAI:2330']);
  assert.deepEqual(pick('DK0010244508'), { name: 'AP Moller-Maersk A/S', country: 'DK', listings: ['XCSE:MAERSK B'] });
  assert.deepEqual(pick('GB0000961622').listings, ['XLON:BBY']);
  assert.deepEqual(pick('CZ1008000310').listings, ['XPRA:DSPW']);
  assert.equal(pick('LU1598757687').listings[0], 'XAMS:MT', 'several listings: the first is the most likely one');
});

test('source link, ticker hint and suggestions only', () => {
  const o = readAnswer('SE0014428447', REC.SE0014428447);
  assert.match(o.sourceUrl, /^https:\/\/www\.openfigi\.com\/id\/[A-Z0-9]{12}$/);
  assert.ok(o.tickerHint, 'Nordic ticker without a known class gets the A/B hint');
  assert.equal(readAnswer('SE0000106205', REC.SE0000106205).tickerHint, null);
  assert.equal(readAnswer('SE0000000000', [{ warning: 'No identifier found.' }]).error, 'not_found');
});

test('names and tickers', () => {
  assert.deepEqual(readName('VOLVO AB-B SHS'), { name: 'Volvo AB', shareClass: 'B' });
  assert.deepEqual(readName('PEAB AB-CLASS B'), { name: 'Peab AB', shareClass: 'B' });
  assert.deepEqual(readName('HOCHTIEF AG'), { name: 'Hochtief AG', shareClass: null });
  assert.equal(readName('SIEMENS ENERGY GMBH').name, 'Siemens Energy GmbH');
  assert.equal(exchangeTicker('ERICB', 'B'), 'ERIC B');
  assert.equal(exchangeTicker('LMGAB', null), 'LMGAB', 'a ticker that just ends in B is left alone');
});

test('one OpenFIGI request of at most 10 jobs; bad input and failures never throw', async () => {
  for (const i of Object.keys(REC)) assert.ok(buildJobs(i).length <= 10);
  let calls = 0;
  const ok = async (url, init) => { calls++; assert.equal(url, OPENFIGI_URL); assert.equal(JSON.parse(init.body)[0].idValue, 'SE0030361606'); return new Response(JSON.stringify(REC.SE0030361606)); };
  assert.equal((await lookupIsin(' se0030361606 ', { fetchImpl: ok })).listings[0].symbol, 'LMGAB');
  assert.equal(calls, 1);
  assert.equal((await lookupIsin('SE0030361607', { fetchImpl: ok })).error, 'invalid_isin');
  assert.equal(calls, 1, 'an invalid ISIN makes no request');
  assert.equal((await lookupIsin('SE0030361606', { fetchImpl: async () => new Response('', { status: 429 }) })).error, 'lookup_busy');
  assert.equal((await lookupIsin('SE0030361606', { fetchImpl: async () => new Response('oops', { status: 500 }) })).error, 'lookup_unavailable');
  assert.equal((await lookupIsin('SE0030361606', { fetchImpl: async () => { throw new Error('down'); } })).error, 'lookup_unavailable');
  assert.equal((await lookupIsin('SE0030361606', { fetchImpl: async () => new Response('{"not":"a list"}') })).error, 'lookup_unavailable');
  let sent;
  await lookupIsin('SE0030361606', { apiKey: 'k', fetchImpl: async (u, init) => { sent = init.headers; return new Response('[]'); } });
  assert.equal(sent['x-openfigi-apikey'], 'k');
});

test('Chinese ISINs try Hong Kong first (H-shares), then Shanghai and Shenzhen', () => {
  assert.deepEqual(candidateMics('CNE100000437').slice(0, 3), ['XHKG', 'XSHG', 'XSHE']);
});

test('H-share marker and Bloomberg "CO L" are tidied', () => {
  assert.deepEqual(readName('SHANGHAI ELECTRIC GRP CO L-H'), { name: 'Shanghai Electric GRP Co Ltd', shareClass: null });
  assert.deepEqual(readName('DONGFANG ELECTRIC CORP LTD-H'), { name: 'Dongfang Electric Corp Ltd', shareClass: null });
});
