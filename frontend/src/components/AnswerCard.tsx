import type { Answer } from "../api/types";
import CitationList from "./CitationList";
import TraceFooter from "./TraceFooter";

export default function AnswerCard({ answer }: { answer: Answer }) {
  return (
    <div className={`card answer ${answer.abstained ? "abstained" : "cited"}`}>
      <div className="answer-head">
        <span className={`status ${answer.abstained ? "status-abstain" : "status-cited"}`}>
          {answer.abstained ? "Abstention" : "Réponse citée"}
        </span>
        {!answer.abstained && (
          <span className="muted small">
            {answer.citations.length} source{answer.citations.length > 1 ? "s" : ""}
          </span>
        )}
      </div>
      <p className="answer-text">{answer.answer}</p>
      {answer.citations.length > 0 && <CitationList citations={answer.citations} />}
      <TraceFooter answer={answer} />
    </div>
  );
}
