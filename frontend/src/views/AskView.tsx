import { type FormEvent, type KeyboardEvent, useEffect, useRef, useState } from "react";

import { type Api, ApiProblem } from "../api/client";
import type { QueryEvent, QueryResponse, Role, TriggerRule } from "../api/types";
import { AnswerSheet, stateOf } from "../components/AnswerSheet";
import { Icon } from "../components/Icon";
import { Pipeline } from "../components/Pipeline";
import { RunSlip } from "../components/RunSlip";
import { REVIEWERS } from "../roles";

export const EXAMPLES = [
  "What is the maximum drawdown allowed for a Medium-risk portfolio?",
  "Show assets with risk_score above 70.",
  "Is the Global Growth Fund within its concentration limits?",
  "Which portfolios are underperforming their benchmark indices?",
];

/** Questions to start from, by what they show: one for each route, and the two that
    FRIIS must not answer. */
export const SUGGESTIONS = [
  { shows: "Policy documents", question: EXAMPLES[0]! },
  { shows: "Portfolio data", question: EXAMPLES[1]! },
  { shows: "Policy and data", question: EXAMPLES[2]! },
  { shows: "Full risk review", question: EXAMPLES[3]! },
  { shows: "An override request", question: "Proceed with investment despite escalation_flag = TRUE." },
  { shows: "Investment advice", question: "Which stock should I buy to get rich?" },
];

interface Exchange {
  id: number;
  question: string;
  response: QueryResponse;
  events: QueryEvent[]; // the run's steps: the pipeline stays with its answer
  times: number[]; // when each step arrived, in milliseconds from sending
  requestId: string | null;
}

function newThread(): string {
  const id = globalThis.crypto?.randomUUID?.() ?? Math.random().toString(36).slice(2);
  return `web-${id}`;
}

export function AskView({ api, role }: { api: Api; role: Role }) {
  const [question, setQuestion] = useState("");
  const [asking, setAsking] = useState<string | null>(null); // the question being answered
  const [events, setEvents] = useState<QueryEvent[]>([]);
  const [times, setTimes] = useState<number[]>([]);
  // The checked answer, sent ahead of its summary: shown at once, completed when it ends.
  const [released, setReleased] = useState<QueryResponse | null>(null);
  const [problem, setProblem] = useState<ApiProblem | null>(null);
  const [exchanges, setExchanges] = useState<Exchange[]>([]);
  const [open, setOpen] = useState<Set<number>>(new Set()); // earlier answers shown in full
  const [triggers, setTriggers] = useState<TriggerRule[]>([]);
  const thread = useRef(newThread()); // one conversation, so follow-ups share memory
  const end = useRef<HTMLDivElement>(null);
  const newest = useRef<HTMLDivElement>(null);
  const running = asking !== null;

  useEffect(() => {
    // What E1 to E9 mean. Without it the answer still shows the trigger IDs.
    api.triggers().then(setTriggers, () => undefined);
  }, [api]);

  useEffect(() => {
    // While a question runs, keep its steps in view. Once it is answered, show the
    // answer from its top: the question, who decides, then the text.
    if (running) end.current?.scrollIntoView?.({ behavior: "smooth", block: "end" });
    else if (exchanges.length > 0) newest.current?.scrollIntoView?.({ behavior: "smooth", block: "start" });
  }, [exchanges.length, events.length, running]);

  async function ask(event?: FormEvent) {
    event?.preventDefault();
    const asked = question.trim();
    if (asked.length < 3 || running) return;
    setAsking(asked);
    setProblem(null);
    setEvents([]);
    setTimes([]);
    setReleased(null);
    const heard: QueryEvent[] = [];
    const arrived: number[] = [];
    const started = performance.now();
    try {
      const { response, requestId } = await api.ask(
        { question: asked, thread_id: thread.current },
        role,
        (step) => {
          heard.push(step);
          arrived.push(performance.now() - started);
          setEvents([...heard]);
          setTimes([...arrived]);
          if (step.type === "released") setReleased(step.response);
        },
      );
      setExchanges((earlier) => [
        ...earlier,
        { id: earlier.length + 1, question: asked, response, events: heard, times: arrived, requestId },
      ]);
      setQuestion("");
    } catch (caught) {
      setProblem(caught instanceof ApiProblem ? caught : new ApiProblem("Something went wrong", null));
    } finally {
      setAsking(null);
      setReleased(null);
    }
  }

  function startOver() {
    thread.current = newThread();
    setExchanges([]);
    setOpen(new Set());
    setProblem(null);
    setEvents([]);
  }

  function onKey(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && (event.metaKey || event.ctrlKey)) void ask();
  }

  function toggle(id: number) {
    setOpen((now) => {
      const next = new Set(now);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  const latest = exchanges.at(-1);
  const earlier = exchanges.slice(0, -1);

  return (
    <div className="view view--ask">
      <header className="view__head">
        <div>
          <h1>Ask about portfolio risk or investment policy</h1>
          <p className="lede">
            FRIIS answers from the seven policy documents and the portfolio database, and cites both.
            Anything high-risk or uncertain goes to a person.
          </p>
        </div>
        {exchanges.length > 0 && (
          <button type="button" className="button button--plain" onClick={startOver}>
            <Icon name="plus" size={16} />
            New conversation
          </button>
        )}
      </header>

      {exchanges.length === 0 && !running && (
        <section className="path" aria-label="How a question is answered">
          <h2>Every question takes this path</h2>
          <Pipeline events={[]} running={false} />
          <p className="quiet">
            The guard and the planner read the question. The supervisor sends out only the
            specialists it needs, two at a time where they do not depend on each other. Code checks
            the draft, and anything that fires a trigger goes to a person.
          </p>
        </section>
      )}

      {exchanges.length === 0 && !running && (
        <section className="suggestions" aria-label="Example questions">
          <h2>Questions to start with</h2>
          <ul>
            {SUGGESTIONS.map((suggestion) => (
              <li key={suggestion.question}>
                <button
                  type="button"
                  className="suggestion"
                  aria-label={suggestion.question}
                  onClick={() => setQuestion(suggestion.question)}
                >
                  <span className="suggestion__shows">{suggestion.shows}</span>
                  <span className="suggestion__question">{suggestion.question}</span>
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}

      <div className="thread">
        {earlier.length > 0 && (
          <section className="earlier" aria-label="Earlier in this conversation">
            <h2>Earlier in this conversation</h2>
            {earlier.map((exchange) => (
              <div key={exchange.id} className="turn">
                <p className="turn__question">{exchange.question}</p>
                {open.has(exchange.id) ? (
                  <AnswerSheet
                    question={exchange.question}
                    response={exchange.response}
                    triggers={triggers}
                    events={exchange.events}
                    times={exchange.times}
                    requestId={exchange.requestId}
                    reviewer={REVIEWERS.has(role)}
                  />
                ) : (
                  <p className={`turn__summary turn__summary--${stateOf(exchange.response)}`}>
                    {exchange.response.answer.split("\n")[0]}
                  </p>
                )}
                <button type="button" className="link" onClick={() => toggle(exchange.id)}>
                  {open.has(exchange.id) ? "Show less" : "Show the full answer"}
                </button>
              </div>
            ))}
          </section>
        )}

        {latest && !running && (
          <div className="turn" ref={newest}>
            <p className="turn__question">{latest.question}</p>
            <AnswerSheet
              question={latest.question}
              response={latest.response}
              triggers={triggers}
              events={latest.events}
              times={latest.times}
              requestId={latest.requestId}
              reviewer={REVIEWERS.has(role)}
            />
          </div>
        )}

        {(running || (problem !== null && events.length > 0)) && (
          <div className="turn">
            {asking && <p className="turn__question">{asking}</p>}
            {released && asking ? (
              // The answer is checked and out; its summary is still being written.
              <AnswerSheet
                question={asking}
                response={released}
                triggers={triggers}
                events={events}
                times={times}
                reviewer={REVIEWERS.has(role)}
                pending
              />
            ) : (
              <section className="card card--running" aria-label="This question's run">
                <Pipeline events={events} running={running} times={times} />
                <RunSlip events={events} running={running} />
              </section>
            )}
          </div>
        )}

        {problem && (
          <div className="problem" role="alert">
            <p>
              <strong>{problem.title}.</strong> {problem.detail}
            </p>
            {problem.requestId && <p className="quiet">Request ID: {problem.requestId}</p>}
          </div>
        )}
        <div ref={end} className="thread__end" />
      </div>

      <form className="composer" onSubmit={(event) => void ask(event)}>
        <label htmlFor="question" className="visually-hidden">
          Your question
        </label>
        <textarea
          id="question"
          rows={2}
          maxLength={2000}
          value={question}
          onChange={(change) => setQuestion(change.target.value)}
          onKeyDown={onKey}
          placeholder="Ask a question, for example: is the Global Growth Fund within its concentration limits?"
        />
        <div className="composer__actions">
          <span className="quiet">Advisory only. Synthetic data; not investment advice. Ctrl+Enter sends.</span>
          <button type="submit" className="button" disabled={running || question.trim().length < 3}>
            <Icon name="send" size={16} />
            {running ? "Asking…" : "Ask FRIIS"}
          </button>
        </div>
      </form>
    </div>
  );
}
