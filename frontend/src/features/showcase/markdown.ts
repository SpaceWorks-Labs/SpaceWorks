/**
 * A deliberately tiny markdown subset, parsed to a typed tree (never to an HTML string), so the renderer can only
 * ever emit React elements: nothing the author types can become markup, an attribute or a script.
 *
 * Supported: `#`/`##`/`###` headings, `-`/`*` bullet lists, `1.` numbered lists, blank-line paragraphs, single line
 * breaks, `**bold**`, `*italic*`, and `[label](url)` links whose URL is http or https without credentials.
 */
export type Inline =
  | { kind: "text"; text: string }
  | { kind: "bold" | "italic"; children: Inline[] }
  | { kind: "link"; href: string; children: Inline[] }
  | { kind: "br" };
export type Block =
  | { kind: "heading"; level: 1 | 2 | 3; children: Inline[] }
  | { kind: "paragraph"; children: Inline[] }
  | { kind: "list"; ordered: boolean; items: Inline[][] };

export function safeHref(raw: string): string | null {
  try {
    const url = new URL(raw.trim());
    if ((url.protocol === "http:" || url.protocol === "https:") && url.hostname && !url.username && !url.password) return url.href;
  } catch { /* not a URL */ }
  return null;
}

const TOKEN = /\*\*([^*]+)\*\*|\*([^*\s][^*]*)\*|\[([^\]]+)\]\(([^()\s]*(?:\([^()\s]*\)[^()\s]*)*)\)/;

export function parseInline(source: string): Inline[] {
  const out: Inline[] = [];
  let rest = source;
  while (rest) {
    const match = TOKEN.exec(rest);
    if (!match) { out.push({ kind: "text", text: rest }); break; }
    if (match.index) out.push({ kind: "text", text: rest.slice(0, match.index) });
    if (match[1] !== undefined) out.push({ kind: "bold", children: parseInline(match[1]) });
    else if (match[2] !== undefined) out.push({ kind: "italic", children: parseInline(match[2]) });
    else {
      const href = safeHref(match[4]);
      // An unsafe link degrades to its label as plain text; the URL is dropped.
      if (href) out.push({ kind: "link", href, children: parseInline(match[3]) });
      else out.push({ kind: "text", text: match[3] });
    }
    rest = rest.slice(match.index + match[0].length);
  }
  return out;
}

function lines(inline: string[]): Inline[] {
  return inline.flatMap((line, index) => index ? [{ kind: "br" } as Inline, ...parseInline(line)] : parseInline(line));
}

export function parseMarkdown(source: string): Block[] {
  const blocks: Block[] = [];
  let paragraph: string[] = [];
  let list: { ordered: boolean; items: Inline[][] } | null = null;
  const flush = () => {
    if (paragraph.length) blocks.push({ kind: "paragraph", children: lines(paragraph) });
    if (list) blocks.push({ kind: "list", ...list });
    paragraph = []; list = null;
  };
  for (const raw of source.replace(/\r\n?/g, "\n").split("\n")) {
    const line = raw.trimEnd();
    const heading = /^(#{1,3})\s+(.+)$/.exec(line);
    const bullet = /^\s*[-*]\s+(.+)$/.exec(line);
    const numbered = /^\s*\d+\.\s+(.+)$/.exec(line);
    if (!line.trim()) flush();
    else if (heading) { flush(); blocks.push({ kind: "heading", level: heading[1].length as 1 | 2 | 3, children: parseInline(heading[2]) }); }
    else if (bullet || numbered) {
      const ordered = Boolean(numbered);
      if (paragraph.length || (list && list.ordered !== ordered)) flush();
      list = list ?? { ordered, items: [] };
      list.items.push(parseInline((bullet ?? numbered)![1]));
    } else { if (list) flush(); paragraph.push(line); }
  }
  flush();
  return blocks;
}
