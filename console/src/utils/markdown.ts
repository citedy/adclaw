/**
 * Strip YAML frontmatter from the beginning of a markdown string.
 *
 * Many .md files start with a YAML header wrapped in `---` delimiters.
 * marked / XMarkdown renders `---` as <hr> and the YAML body as plain text.
 * This helper removes the frontmatter block before passing content to the renderer.
 */
export const stripFrontmatter = (s: string): string =>
  s.replace(/^---\r?\n[\s\S]*?\r?\n---\r?\n?/, "");

/**
 * One-line plain-text summary of a markdown string: drops frontmatter,
 * headings and markup, then returns the first sentence of the first
 * paragraph. Returns "" when there is no body text.
 */
export const summarizeMarkdown = (s: string, maxLen = 160): string => {
  if (!s) return "";
  const lines = stripFrontmatter(s)
    .split(/\r?\n/)
    .map((l) => l.trim());
  const paragraph: string[] = [];
  for (const line of lines) {
    if (/^#{1,6}(\s|$)/.test(line) || /^(-{3,}|\*{3,}|`{3,}.*)$/.test(line)) {
      if (paragraph.length) break;
      continue;
    }
    if (!line) {
      if (paragraph.length) break;
      continue;
    }
    paragraph.push(line);
  }
  const text = paragraph
    .join(" ")
    .replace(/^(?:[-*+>]|\d+\.)\s+/, "")
    .replace(/!?\[([^\]]*)\]\([^)]*\)/g, "$1")
    .replace(/(\*\*|__|\*|_|`)/g, "")
    .replace(/\s+/g, " ")
    .trim();
  if (!text) return "";
  const sentence = text.split(/(?<=[.!?])\s/)[0];
  return sentence.length > maxLen ? sentence.slice(0, maxLen) + "…" : sentence;
};
