// Human-readable live step lines for the chat status. Tool inputs, outputs and
// model reasoning are deliberately never surfaced: only a short label per call.

export const TOOL_LABELS: Record<string, string> = {
  // Citedy MCP tools
  "citedy_warm_lead.start": "Finding warm leads",
  "citedy_warm_lead.get": "Reading warm leads",
  "citedy_warm_lead.export": "Exporting warm leads",
  "article.generate": "Writing an article",
  "article.get": "Reading an article",
  "article.list": "Listing articles",
  "article.publish": "Publishing an article",
  "article.unpublish": "Unpublishing an article",
  "article.delete": "Deleting an article",
  "leadmagnet.generate": "Creating a lead magnet",
  "leadmagnet.get": "Reading a lead magnet",
  "leadmagnet.publish": "Publishing a lead magnet",
  "leadmagnet.archive": "Archiving a lead magnet",
  "scout.x": "Scouting X",
  "scout.x.result": "Reading X scout results",
  "scout.reddit": "Scouting Reddit",
  "scout.reddit.result": "Reading Reddit scout results",
  "gaps.generate": "Finding content gaps",
  "gaps.list": "Listing content gaps",
  "adapt.generate": "Adapting content",
  "ingest.create": "Importing a page",
  "ingest.get": "Reading an import",
  "ingest.content.get": "Reading imported content",
  "ingest.batch": "Importing pages",
  "session.create": "Starting a session",
  "social.publish": "Publishing to social",
  "schedule.list": "Checking the schedule",
  "schedule.gaps": "Finding schedule gaps",
  "competitors.discover": "Discovering competitors",
  "competitors.scout": "Scouting competitors",
  "webhooks.register": "Registering a webhook",
  "webhooks.list": "Listing webhooks",
  "webhooks.deliveries": "Checking webhook deliveries",
  "webhooks.delete": "Deleting a webhook",
  "agent.me": "Checking the Citedy profile",
  "agent.health": "Checking Citedy health",
  "agent.status": "Checking Citedy balance",
  "settings.get": "Reading settings",
  "settings.update": "Updating settings",
  "personas.list": "Listing personas",
  "products.create": "Adding a product",
  "products.list": "Listing products",
  "products.delete": "Deleting a product",
  "products.search": "Searching products",
  "seo.meta_tags.check": "Checking meta tags",
  "seo.headings.check": "Checking headings",
  "seo.links.analyze": "Analyzing links",
  "seo.internal_links.plan": "Planning internal links",
  "seo.og.preview": "Previewing social cards",
  "seo.schema.validate": "Validating schema markup",
  "seo.robots.check": "Checking robots.txt",
  "seo.sitemap.check": "Checking the sitemap",
  "media.image.generate": "Creating an image",
  "seo.og_image.generate": "Creating a social card image",
  "brand.scan": "Scanning the brand",
  "brand.scan.get": "Reading brand scan results",
  "shorts.generate": "Creating a short video",
  "shorts.get": "Reading a short video",
  "shorts.script": "Writing a short video script",
  "shorts.avatar": "Creating a video avatar",
  "shorts.merge": "Merging a short video",
  "shorts.publish": "Publishing a short video",
  "gsc.report": "Reading Search Console",
  // Built-in AdClaw tools
  execute_shell_command: "Running a command",
  read_file: "Reading a file",
  write_file: "Writing a file",
  edit_file: "Editing a file",
  append_file: "Editing a file",
  grep_search: "Searching files",
  glob_search: "Searching files",
  browser_use: "Browsing the web",
  desktop_screenshot: "Taking a screenshot",
  get_current_time: "Checking the time",
  send_file_to_user: "Sending a file",
  send_email: "Sending an email",
  publish_to_herenow: "Publishing a page",
  memory_search: "Searching memory",
  write_shared_file: "Saving a shared note",
  read_shared_file: "Reading a shared note",
  list_shared_files: "Listing shared notes",
  patch_skill_script: "Updating a skill",
  get_patch_history: "Reading skill history",
};

const DELEGATE_TOOL = "delegate_to_agent";
const FALLBACK_CITEDY = "Working in Citedy";
const FALLBACK_TOOL = "Using a tool";
const MAX_STEPS = 50;

/** Strip a server prefix: everything up to and including the last "/" or "__". */
export function normalizeToolName(name: string): string {
  const trimmed = name.trim();
  const slash = trimmed.lastIndexOf("/");
  const dunder = trimmed.lastIndexOf("__");
  const cut = Math.max(slash + 1, dunder >= 0 ? dunder + 2 : 0);
  return trimmed.slice(cut);
}

function delegateTarget(args: unknown): string | null {
  let value = args;
  if (typeof value === "string") {
    try {
      value = JSON.parse(value);
    } catch {
      return null;
    }
  }
  if (typeof value !== "object" || value === null) return null;
  const id = (value as Record<string, unknown>).agent_id;
  return typeof id === "string" && id.trim() ? id.trim() : null;
}

export function labelForTool(
  name: string,
  args?: unknown,
  personaName: (id: string) => string = (id) => id,
): string {
  const tool = normalizeToolName(typeof name === "string" ? name : "");
  if (tool === DELEGATE_TOOL) {
    const target = delegateTarget(args);
    return target
      ? `Delegating to ${personaName(target)}`
      : "Delegating to a teammate";
  }
  const known = Object.prototype.hasOwnProperty.call(TOOL_LABELS, tool)
    ? TOOL_LABELS[tool]
    : undefined;
  if (known) return known;
  return tool.includes(".") ? FALLBACK_CITEDY : FALLBACK_TOOL;
}

export interface ToolStep {
  callId: string;
  label: string;
  startedAt: number;
  doneAt: number | null;
}

export interface ToolStepsState {
  steps: ToolStep[];
  /** Persona currently doing the work after a delegation, if any. */
  actor: string | null;
  /** Call id of the delegation that set `actor`. */
  actorCallId: string | null;
}

export const EMPTY_STEPS: ToolStepsState = {
  steps: [],
  actor: null,
  actorCallId: null,
};

export interface ToolStreamEvent {
  kind: "start" | "done";
  callId: string;
  name?: string;
  args?: unknown;
}

function asRecord(value: unknown): Record<string, unknown> | null {
  return typeof value === "object" && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

/**
 * Extract a tool start/done event from a parsed SSE payload.
 * AgentScope runtime shape: message events of type plugin_call / mcp_call carry
 * content[0].data = { call_id, name, arguments }; plugin_call_output carries
 * content[0].data = { call_id, output }. Content-delta events carry the same
 * object in `data`. Anything that does not match returns null.
 */
export function parseToolStreamEvent(payload: unknown): ToolStreamEvent | null {
  const record = asRecord(payload);
  if (!record) return null;

  const type = typeof record.type === "string" ? record.type.toLowerCase() : "";
  const isOutputType = type.includes("call_output");
  const isCallType =
    isOutputType ||
    type.includes("plugin_call") ||
    type.includes("mcp_call") ||
    type.includes("mcp_tool_call") ||
    type.includes("function_call") ||
    type.includes("tool_call");
  const isDataEvent = type === "data" || record.object === "content";
  if (!isCallType && !isDataEvent) return null;

  const content = Array.isArray(record.content) ? record.content : [];
  const data =
    asRecord(asRecord(content[0])?.data) ?? asRecord(record.data) ?? null;
  if (!data) return null;

  const callId = typeof data.call_id === "string" ? data.call_id : "";
  if (!callId) return null;

  const hasOutput = "output" in data;
  const name = typeof data.name === "string" ? data.name : undefined;
  if (isOutputType || hasOutput) {
    return { kind: "done", callId };
  }
  if (!name) return null;
  return { kind: "start", callId, name, args: data.arguments };
}

export function reduceToolSteps(
  state: ToolStepsState,
  event: ToolStreamEvent,
  now: number,
  personaName: (id: string) => string = (id) => id,
): ToolStepsState {
  const index = state.steps.findIndex((step) => step.callId === event.callId);

  if (event.kind === "start") {
    const name = event.name ?? "";
    const label = labelForTool(name, event.args, personaName);
    const isDelegate = normalizeToolName(name) === DELEGATE_TOOL;
    const target = isDelegate ? delegateTarget(event.args) : null;
    let actor = state.actor;
    let actorCallId = state.actorCallId;
    if (target && (index < 0 || state.steps[index].doneAt === null)) {
      actor = personaName(target);
      actorCallId = event.callId;
    }
    if (index >= 0) {
      const existing = state.steps[index];
      if (existing.doneAt !== null || existing.label === label) {
        return { ...state, actor, actorCallId };
      }
      const steps = state.steps.slice();
      steps[index] = { ...existing, label };
      return { steps, actor, actorCallId };
    }
    const steps = [
      ...state.steps,
      { callId: event.callId, label, startedAt: now, doneAt: null },
    ].slice(-MAX_STEPS);
    return { steps, actor, actorCallId };
  }

  if (index < 0 || state.steps[index].doneAt !== null) return state;
  const steps = state.steps.slice();
  steps[index] = { ...steps[index], doneAt: now };
  const clearActor = state.actorCallId === event.callId;
  return {
    steps,
    actor: clearActor ? null : state.actor,
    actorCallId: clearActor ? null : state.actorCallId,
  };
}

export function visibleToolSteps(state: ToolStepsState, max = 3): ToolStep[] {
  return state.steps.slice(-max);
}
