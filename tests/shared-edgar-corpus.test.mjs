import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {normalizeIssuer,pageObservations} from "../scripts/shared-edgar.mjs";

const read = relative => JSON.parse(readFileSync(new URL("../" + relative, import.meta.url), "utf8"));

test("retained EDGAR corpus reconciles with its manifest", () => {
  const index = read("data/sec-companyfacts/index.json");
  const entries = Object.entries(index.issuers);
  assert.ok(entries.length > 0, "empty corpus");
  let count = 0;
  const unique = new Set();
  for (const [cik, meta] of entries) {
    assert.match(cik, /^\d{10}$/);
    assert.equal(meta.path, "data/sec-companyfacts/" + cik + ".json");
    const snapshot = normalizeIssuer(index, read(meta.path), cik);
    assert.equal(snapshot.observations.length, meta.records);
    let offset = 0;
    let seen = 0;
    do {
      const page = pageObservations(snapshot, {offset,limit:250});
      assert.equal(page.total, meta.records);
      for (const observation of page.observations) {
        assert.equal(observation.cik,cik);
        assert.ok(!unique.has(observation.id), "duplicate observation identity");
        unique.add(observation.id);
        seen++;
      }
      offset = page.nextOffset;
    } while (offset !== null);
    assert.equal(seen, meta.records);
    count += seen;
  }
  assert.equal(count, entries.reduce((n,[,meta])=>n+meta.records,0));
  assert.equal(unique.size,count);
  console.log(JSON.stringify({issuers:entries.length,observations:count}));
});
