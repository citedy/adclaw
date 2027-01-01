import assert from "node:assert/strict";
import { fileURLToPath } from "node:url";
import { dirname, resolve } from "node:path";
import { build } from "esbuild";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const result = await build({
  entryPoints: [resolve(root, "src/pages/Chat/toolLabels.ts")],
  bundle: true,
  format: "esm",
  platform: "node",
  write: false,
});
const code = result.outputFiles[0].text;
const mod = await import(
  `data:text/javascript;base64,${Buffer.from(code).toString("base64")}`
);
const {
  labelForTool,
  parseToolStreamEvent,
  reduceToolSteps,
  visibleToolSteps,
  EMPTY_STEPS,
} = mod;

// labelForTool
assert.equal(labelForTool("agent.status"), "Checking Citedy balance");
assert.equal(labelForTool("article.generate"), "Writing an article");
assert.equal(labelForTool("media.image.generate"), "Creating an image");
assert.equal(labelForTool("gsc.report"), "Reading Search Console");
assert.equal(
  labelForTool("webhooks.deliveries"),
  "Checking webhook deliveries",
);
assert.equal(labelForTool("citedy/scout.reddit"), "Scouting Reddit");
assert.equal(
  labelForTool("mcp__citedy__social.publish"),
  "Publishing to social",
);
assert.equal(labelForTool("read_file"), "Reading a file");
assert.equal(labelForTool("brand.unknown"), "Working in Citedy");
assert.equal(labelForTool("mystery_tool"), "Using a tool");
assert.equal(labelForTool("toString"), "Using a tool");

const names = (id) => ({ writer: "Content Writer" })[id] ?? id;
assert.equal(
  labelForTool("delegate_to_agent", '{"agent_id":"writer","task":"x"}', names),
  "Delegating to Content Writer",
);
assert.equal(
  labelForTool("delegate_to_agent", { agent_id: "writer" }, names),
  "Delegating to Content Writer",
);
assert.equal(
  labelForTool("delegate_to_agent", "not json", names),
  "Delegating to a teammate",
);

// parseToolStreamEvent
const start = (callId, name, args) => ({
  object: "message",
  type: "plugin_call",
  status: "completed",
  content: [{ type: "data", data: { call_id: callId, name, arguments: args } }],
});
const out = (callId) => ({
  object: "message",
  type: "plugin_call_output",
  status: "completed",
  content: [{ type: "data", data: { call_id: callId, output: "[]" } }],
});
assert.deepEqual(parseToolStreamEvent(start("c1", "agent.status", "{}")), {
  kind: "start",
  callId: "c1",
  name: "agent.status",
  args: "{}",
});
assert.deepEqual(parseToolStreamEvent(out("c1")), {
  kind: "done",
  callId: "c1",
});
assert.equal(
  parseToolStreamEvent({
    type: "plugin_call",
    status: "in_progress",
    content: [],
  }),
  null,
);
assert.equal(parseToolStreamEvent({ type: "message", content: [] }), null);
assert.equal(parseToolStreamEvent("x"), null);

// reducer: start -> done -> second start
let s = EMPTY_STEPS;
s = reduceToolSteps(s, parseToolStreamEvent(start("c1", "agent.status")), 1000);
assert.equal(visibleToolSteps(s).length, 1);
assert.equal(s.steps[0].doneAt, null);
s = reduceToolSteps(s, parseToolStreamEvent(out("c1")), 2000);
assert.equal(s.steps[0].doneAt, 2000);
s = reduceToolSteps(
  s,
  parseToolStreamEvent(start("c2", "article.generate")),
  3000,
);
assert.deepEqual(
  s.steps.map((x) => [x.label, x.doneAt]),
  [
    ["Checking Citedy balance", 2000],
    ["Writing an article", null],
  ],
);
// duplicate start does not reset the timer; unknown output is ignored
const dup = reduceToolSteps(
  s,
  parseToolStreamEvent(start("c2", "article.generate")),
  9000,
);
assert.equal(dup.steps[1].startedAt, 3000);
assert.equal(reduceToolSteps(s, { kind: "done", callId: "zzz" }, 5000), s);

// last 3 only
for (const id of ["c3", "c4", "c5"]) {
  s = reduceToolSteps(s, parseToolStreamEvent(start(id, "gaps.list")), 4000);
}
assert.deepEqual(
  visibleToolSteps(s).map((x) => x.callId),
  ["c3", "c4", "c5"],
);

// delegation sets and clears the acting persona
let d = reduceToolSteps(
  EMPTY_STEPS,
  parseToolStreamEvent(
    start("d1", "delegate_to_agent", '{"agent_id":"writer"}'),
  ),
  100,
  names,
);
assert.equal(d.actor, "Content Writer");
assert.equal(d.steps[0].label, "Delegating to Content Writer");
d = reduceToolSteps(d, parseToolStreamEvent(out("d1")), 200, names);
assert.equal(d.actor, null);

console.log("ok - tool labels and live step reducer verified");
