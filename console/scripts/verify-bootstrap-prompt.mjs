import assert from "node:assert/strict";
import { fileURLToPath } from "node:url";
import { dirname, resolve } from "node:path";
import { build } from "esbuild";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const result = await build({
  entryPoints: [resolve(root, "src/pages/Chat/bootstrapPrompt.ts")],
  bundle: true,
  format: "esm",
  platform: "node",
  write: false,
});
const code = result.outputFiles[0].text;
const { stripBootstrapGuidance } = await import(
  `data:text/javascript;base64,${Buffer.from(code).toString("base64")}`
);

const guidance =
  "# 🌟 BOOTSTRAP MODE ACTIVATED\n\nSteps...\n\n**Original user message:**\n";

assert.equal(stripBootstrapGuidance(guidance + "Hello"), "Hello");
assert.equal(
  stripBootstrapGuidance(guidance + "\n\n  Hello there"),
  "Hello there",
);
assert.equal(
  stripBootstrapGuidance("# BOOTSTRAP MODE ACTIVATED\n**Original user message:** Hi"),
  "Hi",
);
assert.equal(stripBootstrapGuidance("Just a normal message"), "Just a normal message");
const mid = "Please explain BOOTSTRAP MODE ACTIVATED and **Original user message:** x";
assert.equal(stripBootstrapGuidance(mid), mid);
assert.equal(stripBootstrapGuidance(""), "");
console.log("verify-bootstrap-prompt: ok");
