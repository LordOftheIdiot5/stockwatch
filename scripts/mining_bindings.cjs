// Local stdin/stdout bridge to Wrangler's short-lived bindings. No HTTP listener.
const { createInterface } = require("node:readline");
const { once } = require("node:events");

async function operation(env, req, writable) {
  if (req.op === "sql") {
    if (!/^SELECT /i.test(req.sql) && !(writable && req.sql.startsWith("INSERT INTO nordl_archive_objects_v1 ")))
      throw Error("unexpected query");
    let stmt = env.INDEX.prepare(req.sql);
    if (req.params.length) stmt = stmt.bind(...req.params);
    const result = await stmt.all();
    if (!result.success) throw Error("D1 failed");
    return result.results;
  }
  if (!/^archive\/crypto-mining-revenue\/v1\/[a-z]+\/[\d-]+\/[a-f0-9]{64}\.[a-z0-9]+$/.test(req.key))
    throw Error("unexpected key");
  if (req.op === "get") {
    const obj = await env.ARCHIVE.get(req.key);
    if (!obj) throw Error("missing object");
    return Buffer.from(await obj.arrayBuffer()).toString("base64");
  }
  if (req.op !== "create" || !writable) throw Error("unexpected operation");
  const bytes = Buffer.from(req.data, "base64");
  const sha256 = require("node:crypto").createHash("sha256").update(bytes).digest("hex");
  if (!req.key.includes("/" + sha256 + ".")) throw Error("content address mismatch");
  const created = await env.ARCHIVE.put(req.key, bytes, {
    onlyIf: new Headers({"If-None-Match": "*"}), sha256,
    httpMetadata: {contentType: req.ctype}
  });
  return created !== null;
}

async function main() {
  const { getPlatformProxy } = require("wrangler");
  const proxy = await getPlatformProxy({configPath: process.argv[2], persist: false, remoteBindings: true});
  try {
    for await (const line of createInterface({input: process.stdin, crlfDelay: Infinity})) {
      const result = await operation(proxy.env, JSON.parse(line), process.argv[3] === "write");
      if (!process.stdout.write("P01 " + JSON.stringify(result) + "\n")) await once(process.stdout, "drain");
    }
  } finally {
    await proxy.dispose();
  }
}

if (require.main === module) main().catch(err => {
  console.error("Archive binding failed", err.name, err.cause?.code ?? "");
  process.exit(1);
});
module.exports = {operation};
