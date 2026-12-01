import type { Answer } from "../api/types";

// Labels for RetrievalTrace.fallbacks (backend/eki/domain/services/advanced_retrieval.py, qa.py).
const FALLBACK_LABELS: Record<string, string> = {
  generation_failed: "génération en échec ou délai dépassé",
  rewrite_failed: "reformulation ignorée",
  rerank_failed: "reranking indisponible",
  rerank_unavailable: "reranking indisponible",
  lexical_failed: "recherche lexicale indisponible",
  lexical_unavailable: "recherche lexicale indisponible",
  retrieval_failed: "recherche en échec",
  query_too_long: "question trop longue",
};

export default function TraceFooter({ answer }: { answer: Answer }) {
  const fallbacks = answer.retrieval_trace?.fallbacks ?? [];
  return (
    <footer className="trace">
      <span>trace <code>{answer.trace_id}</code></span>
      <span>{answer.latency_ms} ms</span>
      <span>modèle <code>{answer.model_version}</code></span>
      <span>index <code>{answer.index_version}</code></span>
      {answer.retrieval_trace && <span>mode {answer.retrieval_trace.mode}</span>}
      {answer.abstained && fallbacks.length > 0 && (
        <span className="degraded">
          Mode dégradé : {fallbacks.map((f) => FALLBACK_LABELS[f] ?? f).join(", ")}
        </span>
      )}
    </footer>
  );
}
