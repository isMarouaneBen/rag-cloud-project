import type { Citation } from "../api/types";

export default function CitationList({ citations }: { citations: Citation[] }) {
  return (
    <ul className="citations">
      {citations.map((c, i) => (
        <li key={`${c.doc_id}-${c.page_or_section}-${i}`}>
          <details>
            <summary>
              <code>{c.doc_id}</code> · {c.page_or_section} · <span>{c.title}</span>
            </summary>
            <blockquote>{c.excerpt}</blockquote>
          </details>
        </li>
      ))}
    </ul>
  );
}
