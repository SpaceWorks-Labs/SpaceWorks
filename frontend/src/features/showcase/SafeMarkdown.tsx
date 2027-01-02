import type { ReactNode } from "react";
import { parseMarkdown, type Block, type Inline } from "./markdown";

const inline = (nodes: Inline[]): ReactNode[] => nodes.map((node, index) => {
  switch (node.kind) {
    case "text": return node.text;
    case "br": return <br key={index} />;
    case "bold": return <strong key={index}>{inline(node.children)}</strong>;
    case "italic": return <em key={index}>{inline(node.children)}</em>;
    case "link": return <a key={index} href={node.href} target="_blank" rel="noopener noreferrer nofollow ugc"
      className="font-semibold text-accent-ink underline-offset-2 hover:underline">{inline(node.children)}</a>;
  }
});

function block(item: Block, index: number): ReactNode {
  if (item.kind === "heading") {
    const Tag = item.level === 1 ? "h4" : item.level === 2 ? "h5" : "h6";
    return <Tag key={index} className="font-semibold text-ink">{inline(item.children)}</Tag>;
  }
  if (item.kind === "list") {
    const List = item.ordered ? "ol" : "ul";
    return <List key={index} className={`grid gap-1 pl-5 ${item.ordered ? "list-decimal" : "list-disc"}`}>
      {item.items.map((entry, position) => <li key={position}>{inline(entry)}</li>)}</List>;
  }
  return <p key={index}>{inline(item.children)}</p>;
}

/** Renders author-typed markdown as React elements only (see `markdown.ts`): safe by construction. */
export function SafeMarkdown({ source, className = "" }: { source: string; className?: string }) {
  if (!source.trim()) return null;
  return <div className={`grid gap-2 break-words text-sm text-ink ${className}`}>{parseMarkdown(source).map(block)}</div>;
}
