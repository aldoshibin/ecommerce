import Link from "next/link";
import { Fragment } from "react";

/**
 * Renders the small Markdown subset used by information pages: # / ## headings, - lists, blank-line
 * paragraphs, **bold**, _italic_ and [text](/path or https://…). Everything is rendered as React
 * text — no HTML from the content is ever injected.
 */
function inline(text, keyBase) {
  const out = [];
  const re = /\*\*(.+?)\*\*|_(.+?)_|\[([^\]]+)\]\(((?:\/(?!\/)|https:\/\/)[^)\s]*)\)/g;
  let last = 0;
  let m;
  let i = 0;
  while ((m = re.exec(text))) {
    if (m.index > last) out.push(text.slice(last, m.index));
    const k = `${keyBase}-${i++}`;
    if (m[1]) out.push(<strong key={k}>{m[1]}</strong>);
    else if (m[2]) out.push(<em key={k}>{m[2]}</em>);
    else if (m[4].startsWith("/")) out.push(<Link key={k} href={m[4]} className="text-primary underline">{m[3]}</Link>);
    else out.push(<a key={k} href={m[4]} className="text-primary underline" rel="noopener noreferrer" target="_blank">{m[3]}</a>);
    last = re.lastIndex;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

export function Markdown({ source }) {
  const blocks = (source || "").replace(/\r\n/g, "\n").split(/\n{2,}/);
  return (
    <div className="grid gap-4 leading-relaxed">
      {blocks.map((block, bi) => {
        const lines = block.split("\n").filter((l) => l.trim());
        const out = [];
        let list = [];
        const flush = () => {
          if (list.length) out.push(<ul key={`ul-${out.length}`} className="ml-5 grid list-disc gap-1">{list}</ul>);
          list = [];
        };
        lines.forEach((line, li) => {
          const k = `${bi}-${li}`;
          const h = /^(#{1,3})\s+(.*)$/.exec(line);
          const item = /^\s*[-*]\s+(.*)$/.exec(line);
          if (item) return list.push(<li key={k}>{inline(item[1], k)}</li>);
          flush();
          if (h) {
            const level = h[1].length;
            const cls = level === 1 ? "mt-2 text-xl font-semibold" : "mt-1 text-lg font-semibold";
            out.push(level === 1 ? <h2 key={k} className={cls}>{inline(h[2], k)}</h2> : <h3 key={k} className={cls}>{inline(h[2], k)}</h3>);
          } else out.push(<p key={k}>{inline(line, k)}</p>);
          return undefined;
        });
        flush();
        return <Fragment key={bi}>{out}</Fragment>;
      })}
    </div>
  );
}
