// Mirrors of the backend contracts. Keep field names identical to:
//   backend/eki/domain/models.py   (Answer, Citation, RetrievalTrace, Role)
//   backend/eki/api/schemas.py     (TokenResponse, HealthResponse, ErrorResponse)
// `npm run typecheck` runs in CI; a renamed field on either side must be changed in both.

export type Role = "it" | "rh" | "admin";

export interface Citation {
  doc_id: string;
  title: string;
  page_or_section: string;
  excerpt: string;
}

export interface RetrievalTrace {
  mode: string;
  query_count: number;
  candidates: number;
  context_chunks: number;
  context_chars: number;
  reranked: boolean;
  fallbacks: string[];
  stage_ms: Record<string, number>;
  tokens_in: number;
  tokens_out: number;
}

export interface Answer {
  answer: string;
  citations: Citation[];
  abstained: boolean;
  trace_id: string;
  latency_ms: number;
  model_version: string;
  index_version: string;
  retrieved_doc_ids: string[];
  tokens_in: number;
  tokens_out: number;
  retrieval_trace?: RetrievalTrace | null;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
  role: Role;
  username: string;
}

export interface HealthResponse {
  status: string;
  index_version: string;
  embedding_model: string;
  llm_model: string;
  retrieval_mode: string;
  chunks_per_scope: Record<string, number>;
  frontend: boolean;
}

export interface ErrorResponse {
  error: string;
  detail: string;
  trace_id: string;
}

export const MAX_QUESTION_CHARS = 2000; // backend/eki/api/schemas.py MAX_QUESTION_CHARS
