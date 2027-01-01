export function resolveRequestSessionId(
  tabSessionId: string,
  windowSessionId: string | undefined,
  messageSessionId: string | undefined,
): string {
  return tabSessionId || windowSessionId || messageSessionId || "";
}
