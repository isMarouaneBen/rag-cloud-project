import { useState, type FormEvent } from "react";
import { ApiError, query } from "../api/client";
import { MAX_QUESTION_CHARS, type Answer } from "../api/types";
import type { Session } from "../App";
import AnswerCard from "../components/AnswerCard";

interface Exchange {
  id: number;
  question: string;
  answer?: Answer;
  error?: ApiError;
}

interface Props {
  session: Session;
  onExpired: () => void;
}

export default function Chat({ session, onExpired }: Props) {
  const [question, setQuestion] = useState("");
  const [exchanges, setExchanges] = useState<Exchange[]>([]);
  const [busy, setBusy] = useState(false);

  const trimmed = question.trim();
  const tooLong = question.length > MAX_QUESTION_CHARS;
  const canSend = trimmed.length > 0 && !tooLong && !busy;

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!canSend) return;
    const id = Date.now();
    setExchanges((list) => [{ id, question: trimmed }, ...list]);
    setBusy(true);
    try {
      const answer = await query(session.token, trimmed);
      setExchanges((list) => list.map((x) => (x.id === id ? { ...x, answer } : x)));
      setQuestion("");
    } catch (err) {
      const error = err instanceof ApiError ? err : new ApiError(0, {}, "-");
      if (error.status === 401) {
        onExpired();
        return;
      }
      setExchanges((list) => list.map((x) => (x.id === id ? { ...x, error } : x)));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="chat">
      <form className="card ask" onSubmit={submit}>
        <label htmlFor="question">
          Votre question <span className="muted">(rôle {session.role})</span>
        </label>
        <textarea
          id="question"
          rows={3}
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          placeholder="Ex. : Comment me connecter au VPN ?"
          maxLength={MAX_QUESTION_CHARS + 200}
        />
        <div className="ask-footer">
          <span className={`counter ${tooLong ? "error" : "muted"}`}>
            {question.length} / {MAX_QUESTION_CHARS}
          </span>
          <button type="submit" disabled={!canSend}>
            {busy ? "Recherche…" : "Envoyer"}
          </button>
        </div>
      </form>

      {exchanges.map((exchange) => (
        <article key={exchange.id} className="exchange">
          <p className="question">
            <span className="muted">Question</span> {exchange.question}
          </p>
          {exchange.answer && <AnswerCard answer={exchange.answer} />}
          {exchange.error && (
            <div className="card error-card">
              <strong>Erreur {exchange.error.status || ""}</strong> {exchange.error.detail}
              <div className="muted small">trace {exchange.error.traceId}</div>
            </div>
          )}
          {!exchange.answer && !exchange.error && <div className="card pending">Recherche en cours…</div>}
        </article>
      ))}
    </section>
  );
}
