const MARKER = "**Original user message:**";

/**
 * The backend BootstrapHook prepends internal first-run instructions to the
 * user's first message. Return only the real user text for display.
 */
export function stripBootstrapGuidance(text: string): string {
  const head = text.trimStart();
  if (!head.startsWith("#")) return text;
  if (!head.slice(0, 40).includes("BOOTSTRAP MODE ACTIVATED")) return text;
  const idx = head.lastIndexOf(MARKER);
  if (idx === -1) return text;
  return head.slice(idx + MARKER.length).trim();
}
