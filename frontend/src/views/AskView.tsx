import { type FormEvent, useEffect, useRef, useState } from "react";

import { type Api, ApiProblem } from "../api/client";
import type { QueryEvent, QueryResponse, Role, TriggerRule } from "../api/types";
import { AnswerSheet, stateOf } from "../components/AnswerSheet";
import { RunSlip } from "../components/RunSlip";

export const EXAMPLES = [
  "What is the maximum drawdown allowed for a Medium-risk portfolio?",
  "Show assets with risk_score above 70.",
  "Is the Global Growth Fund within its concentration limits?",
  "Which portfolios are underperforming their benchmark indices?",
];

interface Exchange {
  question: string;
  response: QueryResponse;
  events: QueryEvent[]; // the run's steps: the routing slip stays with its answer
  requestId: string | null;
}

function newThread(): string {
  const id = globalThis.crypto?.randomUUID?.() ?? Math.random().toString(36).slice(2);
  return `web-${id}`;
}

export function AskView({ api, role }: { api: Api; role: Role }) {
  const [question, setQuestion] = useState("");
  const [events, setEvents] = useState<QueryEvent[]>([]);
  const [running, setRunning] = useState(false);
  const [problem, setProblem] = useState<ApiProblem | null>(null);
  const [exchanges, setExchanges] = useState<Exchange[]>([]);
  const [triggers, setTriggers] = useState<TriggerRule[]>([]);
  const thread = useRef(newThread()); // one conversation per visit, so follow-ups share memory

  useEffect(() => {
    // What E1 to E9 mean. Without it the answer still shows the trigger IDs.
    api.triggers().then(setTriggers, () => undefined);
  }, [api]);

  async function ask(event: FormEvent) {
    event.preventDefault();
    const asked = question.trim();
    if (asked.length < 3 || running) return;
    setRunning(true);
    setProblem(null);
    setEvents([]);
    const heard: QueryEvent[] = [];
    try {
      const { response, requestId } = await api.ask(
        { question: asked, thread_id: thread.current },
        role,
        (step) => {
          heard.push(step);
          setEvents([...heard]);
        },
      );
      setExchanges((earlier) => [{ question: asked, response, events: heard, requestId }, ...earlier]);
      setQuestion("");
    } catch (caught) {
      setProblem(caught instanceof ApiProblem ? caught : new ApiProblem("Something went wrong", null));
    } finally {
      setRunning(false);
    }
  }

  const [latest, ...earlier] = exchanges;

  return (
    <div className="view">
      <h1>Ask about portfolio risk or investment policy</h1>
      <p className="lede">
        FRIIS answers from the seven policy documents and the portfolio database, and cites both.
        Anything high-risk or uncertain goes to a person.
      </p>

      <form className="composer" onSubmit={ask}>
        <label htmlFor="question">Your question</label>
        <textarea
          id="question"
          rows={3}
          maxLength={2000}
          value={question}
          onChange={(change) => setQuestion(change.target.value)}
          placeholder="For example: is the Global Growth Fund within its concentration limits?"
        />
        <div className="composer__actions">
          <button type="submit" className="button" disabled={running || question.trim().length < 3}>
            {running ? "Asking…" : "Ask FRIIS"}
          </button>
          <span className="quiet">Advisory only. Synthetic data; not investment advice.</span>
        </div>
      </form>

      {exchanges.length === 0 && !running && (
        <section className="examples" aria-label="Example questions">
          <h2>Questions to start with</h2>
          <ul>
            {EXAMPLES.map((example) => (
              <li key={example}>
                <button type="button" className="link" onClick={() => setQuestion(example)}>
                  {example}
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}

      {(running || (problem !== null && events.length > 0)) && (
        <section className="running" aria-label="This question's run">
          <RunSlip events={events} running={running} />
        </section>
      )}

      {problem && (
        <div className="problem" role="alert">
          <p>
            <strong>{problem.title}.</strong> {problem.detail}
          </p>
          {problem.requestId && <p className="quiet">Request ID: {problem.requestId}</p>}
        </div>
      )}

      {latest && (
        <AnswerSheet
          question={latest.question}
          response={latest.response}
          triggers={triggers}
          events={latest.events}
          requestId={latest.requestId}
        />
      )}

      {earlier.length > 0 && (
        <section className="earlier" aria-label="Earlier in this conversation">
          <h2>Earlier in this conversation</h2>
          <ul>
            {earlier.map((exchange, index) => (
              <li key={`${exchange.question}-${index}`} className={`earlier__item earlier__item--${stateOf(exchange.response)}`}>
                <p className="earlier__question">{exchange.question}</p>
                <p className="quiet">{exchange.response.answer.split("\n")[0]}</p>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
