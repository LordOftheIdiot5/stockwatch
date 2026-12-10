# A02-11 — offline operational integrity research

**Review only. No execution authority, workflow integration, credentials, deployment or provider access.** Parent 45ec0489b770bf2bab8989d2b2d549d528953d00. Research artifacts are not approved production changes.

## Git store boundary
Require a controller-owned, quiescent, complete standalone SHA-1 checkout, populated without candidate execution. Obtain independently authenticated base/head commit and tree pins. Reject grafts, shallow history, promisor state, alternates, replacement refs, unexpected configuration/includes, symlink/hardlink metadata, lock files, missing/corrupt objects, incorrect HEAD, dirty or incomplete index/worktree. Run full strict fsck, ancestry and raw-byte blob checks. No candidate-configured commands or network; use a scrubbed subprocess environment and inherited kernel socket denial. All results are advisory. A legitimate clone with unsupported config must be reconstructed as a clean isolated snapshot, not weakened by accepting arbitrary config. This module has not been inserted into the old operational preflight. No claim of resistance to a writer racing verification; protected ownership, exclusive/quiescent snapshot, authenticated pins and final live revalidation are required. Full repository graph was not materialized here.

## Protected ledger boundary
Model uses a store and a separately pinned anchor (path, inode/device, epoch, sequence and full canonical-state digest). Every participant serializes through the anchor, checks store identity and anchor agreement, then commits store and advances anchor. A crash between commits deliberately quarantines the store; do not silently repair or recreate it. Different runs cannot claim the same logical effect key. A newly observed attempt revokes prior pending intent and makes prior executing intent unknown; conflicting receipt poisons the attempt. Reconciliation is a simulated transition, not authenticated downstream proof. No automatic retry of unknown/revoked effects. Research inputs assume authentic observation, protected pins and correct domain-specific effect-key derivation. A negative-control test restores both local files and reproduces a replay: two SQLite files are not independent durable rollback protection. Production requires an independently protected monotonic checkpoint, external identity and restore/recovery protocol, trusted authenticated receipt acquisition, role-bound owner approval, current-attempt and ref freshness, durable logical-effect identity/fencing, idempotent downstream executor or readback reconciliation. No authority in model; all review results have authorizesExecution=false. SQLite whole-state hashing and serialization are bounded research choices, not a production scale or availability design.

## Native tests
Python 3.13.5 / Git 2.47.3, 29 Git + 22 ledger = 51/51, 1.446 s combined; no production database. Disposable real local Git repositories, SQLite databases and subprocess crash probes. One test explicitly demonstrates the combined-rollback limitation rather than fixing it. Inherited libseccomp denies socket/connect/bind/listen/accept/accept4/io_uring; IPv4, IPv6 and Unix socket creation probes returned EPERM; anonymous IPC allowed. Scrubbed environment and closed inherited nonstdio FDs. This is not a complete hostile-code sandbox. Reproduce from the four exact files in isolated scratch with the A02-09 offline launcher:
```bash
python /path/to/offline.py /usr/bin/python3 -B -m unittest -v test_git_integrity test_ledger_model
```
Verify SHA256 before/after. Exact Git blob identities:
- git_integrity.py 0de3521990e06874d5e894e2eae1e768025003e4
- test_git_integrity.py ca4e6840ea5ae5d8774f763a421497702e6b564e
- ledger_model.py e3f7b7257caf45ae6b86b0269edf887324e30e4a
- test_ledger_model.py 373730ad13cff40837328360578437b2a8280081

## Public wrapper: exact API-blob acquisition alternative
The historical accepted financial-stage commit remains 0c88057b604086e90361027256cc36366e0a1926. Full archive retrieval still blocked. A real workflow sample was retrieved via authenticated connector in base64, transferred losslessly, decoded and independently Git-hashed locally: .github/workflows/pages.yml, 1,971 bytes, blob e476ba6029d8865536d6d433d209f81e3184186d, SHA256 c95d6a46a753346cd2c2c20b2e4750141189573b9c1ce558f57723893788321a. One file is not the native wrapper. Suggested owner-controlled route uses existing authenticated gh CLI (read-only contents) and exact blob IDs from the nontruncated tree, rather than archive DNS or a full clone. Keep acquisition separate from offline execution. The following proposed acquisition recipe has NOT been run end-to-end here. It verifies the whole workflow inventory independently before fetching bytes and refuses partial materialization.
```python
import base64, hashlib, json, pathlib, subprocess, tempfile
repo = "LordOfTheIdiot5/stockwatch"
commit = "0c88057b604086e90361027256cc36366e0a1926"
def api(path):
    return json.loads(subprocess.check_output(["gh","api","--method","GET",f"repos/{repo}/{path}"]))
tree = api(f"git/trees/{commit}?recursive=1")
assert not tree["truncated"]
extra = {"tests/test_public_pages_v122.py":"f3cbc394d55c22e7d601c28ac1e85ff3b7a2a09e",
         "scripts/build_public_pages_v122.py":"e7abf8222c49ca7417c471358fd22d620baf0ee0",
         "scripts/verify_pages_release.py":"7f906ab74da908d169528ecec6ca7dd13db0af32",
         "scripts/public-pages-manifest-v122.json":"d76211bee94ce40fae616e587ddaddb1cdb95227"}
rows = {r["path"]:r for r in tree["tree"] if r["type"]=="blob"}
wf = {p:r["sha"] for p,r in rows.items() if p.startswith(".github/workflows/") and p.count("/")==2 and p.endswith((".yml",".yaml"))}
assert len(wf)==138
manifest = "".join(p+"\t"+s+"\n" for p,s in sorted(wf.items())).encode()
assert hashlib.sha1(manifest).hexdigest()=="882cb1b3c624c1fccb6d4df61d36fe9f7c936106"
assert all(rows[p]["sha"]==s for p,s in extra.items())
root = pathlib.Path(tempfile.mkdtemp(prefix="a02-public-exact-"))
for p,s in {**wf,**extra}.items():
    assert rows[p]["mode"]=="100644"
    blob=api("git/blobs/"+s)
    assert blob["encoding"]=="base64" and blob["sha"]==s
    raw=base64.b64decode("".join(blob["content"].split()),validate=True)
    assert hashlib.sha1(f"blob {len(raw)}\0".encode()+raw).hexdigest()==s
    dest=root/p
    dest.parent.mkdir(parents=True,exist_ok=True)
    with dest.open("xb") as f: f.write(raw)
assert sum((root/p).stat().st_size for p in wf)==256732
print(root)
```
Then disconnect network or use the verified socket-denying launcher; verify the 142 exact hashes again and run only `python -B tests/test_public_pages_v122.py -v PublicPagesTest.test_every_pages_upload_uses_isolated_artifact` in that root, plus post-hash comparison. Do not run a workflow or upload an artifact. Native public remains 10/11; the earlier 138/138 source-equivalent assertion remains non-native.

## Baseline / readiness
Current reviewed main af36d6182eea16616da1591fc301ce9a438f7428 versus frozen base aced81779b028d26ec842e3eaa6b1d37a1b309a7: 45 data-only changes, no collisions with 84 financial-stage additions or 53 prior operational additions, no stage/operational overlap. Complete nontruncated trees; no repin or newly accepted composed candidate. Preserve all 45 changes and re-accept exact current baseline and final composed artifacts after explicit owner review. Existing 256 financial JS, 35 Python, 10 lifecycle, 94 accounting and 173 operational tests are prior scope only; no count inflation. Newly tested 51 research cases must be independently reviewed and integrated before their results can support actual operational release. B1-A/B/C HOLD: final native public wrapper, trusted Git store/authenticated current pins, independent monotonic anchor and recovery, authenticated controller bootstrap and protected key/authority separation, final executor/effect verification, compatible branch protections/automated data writers, fresh baseline acceptance, owner release decision. No settings, production changes, merge, deployment, dispatch, exports or spending.
