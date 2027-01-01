import assert from "node:assert/strict";
import { fileURLToPath } from "node:url";
import { dirname, resolve } from "node:path";
import { build } from "esbuild";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const result = await build({
  entryPoints: [resolve(root, "src/pages/Chat/sessionId.ts")],
  bundle: true,
  format: "esm",
  platform: "node",
  write: false,
});
const code = result.outputFiles[0].text;
const { resolveRequestSessionId } = await import(
  `data:text/javascript;base64,${Buffer.from(code).toString("base64")}`
);

assert.equal(
  resolveRequestSessionId("p1::console--default", "w1", "m1"),
  "p1::console--default",
);
assert.equal(resolveRequestSessionId("", "w1", "m1"), "w1");
assert.equal(resolveRequestSessionId("", undefined, "m1"), "m1");
assert.equal(resolveRequestSessionId("", "", ""), "");
assert.equal(resolveRequestSessionId("", undefined, undefined), "");
console.log("verify-session-id: ok");
