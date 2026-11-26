"use client";

import { motion } from "motion/react";
import { type CSSProperties, type FormEvent, type KeyboardEvent, useEffect, useRef, useState } from "react";

import { type Api, ApiProblem } from "../api/client";
import type { QueryEvent, QueryResponse, Role, TriggerRule } from "../api/types";
import { AnswerSheet, stateOf } from "../components/AnswerSheet";
import { Icon } from "../components/Icon";
import { Pipeline } from "../components/Pipeline";
import { RunSlip } from "../components/RunSlip";
import { REVIEWERS } from "../roles";
import { EXAMPLES, SUGGESTIONS } from "../suggestions";
import { EASE_OUT, Presence } from "../ui/motion";

export { EXAMPLES, SUGGESTIONS };

/** The longest question the API accepts, and where the box starts counting down. */
const LONGEST = 2000;
const COUNT_FROM = 1600;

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

export function AskView({
  api,
  role,
  prefill = null,
  onPrefilled,
  onEscalated,
}: {
  api: Api;
  role: Role;
  /** A question to put in the box (an example chosen elsewhere). It is never sent for
      the reader: a question costs a model call. */
  prefill?: string | null;
  /** The prefill is in the box. */
  onPrefilled?: () => void;
  /** An answer went to a person: a ticket was opened. */
  onEscalated?: () => void;
}) {
  const [question, setQuestion] = useState(prefill ?? "");
  const [taken, setTaken] = useState(prefill);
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
  const shown = useRef(false); // whether this question's answer was scrolled to already
  const box = useRef<HTMLTextAreaElement>(null);
  const running = asking !== null;

  // A new prefill replaces what is in the box; the same one twice is taken once.
  if (prefill !== taken) {
    setTaken(prefill);
    if (prefill) setQuestion(prefill);
  }
  useEffect(() => {
    if (!prefill) return;
    onPrefilled?.();
    box.current?.focus();
  }, [prefill, onPrefilled]);

  useEffect(() => {
    // What E1 to E9 mean. Without it the answer still shows the trigger IDs.
    api.triggers().then(setTriggers, () => undefined);
  }, [api]);

  const out = released !== null; // the checked answer is on the page
  useEffect(() => {
    // While a question runs, keep its steps in view.
    if (running && !out) end.current?.scrollIntoView?.({ behavior: "smooth", block: "end" });
  }, [events.length, running, out]);
  useEffect(() => {
    // Once the answer is out, show it from its top: the question, who decides, then the
    // text. Once only: a reader who has moved on while the summary was being written
    // is left where they are when it arrives.
    if (out) {
      shown.current = true;
      newest.current?.scrollIntoView?.({ behavior: "smooth", block: "start" });
    } else if (running) {
      shown.current = false; // a new question: its answer has not been shown yet
    } else if (exchanges.length > 0 && !shown.current) {
      newest.current?.scrollIntoView?.({ behavior: "smooth", block: "start" });
    }
  }, [out, running, exchanges.length]);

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
      if (response.escalation.required) onEscalated?.();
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
  const fresh = exchanges.length === 0 && !running;
  const reviewer = REVIEWERS.has(role);

  // One question box. On a new conversation it sits under the heading, where the eye
  // is; once there is a conversation it stays at the foot of the page. It is the same
  // element in both places (the key), so what is typed in it stays.
  const composer = (
    <form
      key="composer"
      className={`composer${running ? " composer--busy" : ""}${fresh ? " composer--first" : ""}`}
      onSubmit={(event) => void ask(event)}
    >
      <label htmlFor="question" className="visually-hidden">
        Your question
      </label>
      <textarea
        id="question"
        ref={box}
        rows={2}
        maxLength={LONGEST}
        value={question}
        onChange={(change) => setQuestion(change.target.value)}
        onKeyDown={onKey}
        placeholder="Ask a question, for example: is the Global Growth Fund within its concentration limits?"
      />
      <div className="composer__actions">
        <span className="quiet">
          Advisory only. Synthetic data; not investment advice. Ctrl+Enter sends.
          {question.length >= COUNT_FROM && (
            <span className="composer__count">
              {" "}
              {question.length.toLocaleString()} of {LONGEST.toLocaleString()} characters.
            </span>
          )}
        </span>
        <button type="submit" className="button" disabled={running || question.trim().length < 3}>
          {running ? <span className="spinner" aria-hidden="true" /> : <Icon name="send" size={16} />}
          {running ? "Asking…" : "Ask FRIIS"}
        </button>
      </div>
    </form>
  );

  return (
    <div className="view view--ask">
      <header className={`view__head ${fresh ? "view__head--hero" : "view__head--small"}`}>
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

      {fresh && composer}

      {fresh && (
        <section className="starts" aria-label="Example questions">
          <h2>Questions to start with</h2>
          <ul>
            {SUGGESTIONS.map((suggestion, index) => (
              <li key={suggestion.question} className="rise" style={{ "--i": index } as CSSProperties}>
                <button
                  type="button"
                  className={`start start--${suggestion.tone}`}
                  aria-label={suggestion.question}
                  onClick={() => {
                    setQuestion(suggestion.question);
                    box.current?.focus();
                  }}
                >
                  <span className="start__shows">{suggestion.shows}</span>
                  <span className="start__question">{suggestion.question}</span>
                  <span className="start__go" aria-hidden="true">
                    <Icon name="arrow" size={16} />
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}

      {fresh && (
        <section className="path panel" aria-label="How a question is answered">
          <h2>Every question takes this path</h2>
          <Pipeline events={[]} running={false} />
          <p className="path__says">
            The guard and the planner read the question. The supervisor sends out only the
            specialists it needs, two at a time where they do not depend on each other. Code checks
            the draft, and anything that fires a trigger goes to a person.
          </p>
        </section>
      )}

      <div className="thread">
        {earlier.length > 0 && (
          <section className="earlier" aria-label="Earlier in this conversation">
            <h2>Earlier in this conversation</h2>
            {earlier.map((exchange) => (
              <div key={exchange.id} className="turn turn--earlier">
                <p className="turn__question">{exchange.question}</p>
                {open.has(exchange.id) ? (
                  <AnswerSheet
                    question={exchange.question}
                    response={exchange.response}
                    triggers={triggers}
                    events={exchange.events}
                    times={exchange.times}
                    requestId={exchange.requestId}
                    reviewer={reviewer}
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
          <motion.div
            key={latest.id}
            className="turn"
            ref={newest}
            initial={{ opacity: 0, y: 18 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.5, ease: EASE_OUT }}
          >
            <p className="turn__question">{latest.question}</p>
            <AnswerSheet
              question={latest.question}
              response={latest.response}
              triggers={triggers}
              events={latest.events}
              times={latest.times}
              requestId={latest.requestId}
              reviewer={reviewer}
            />
          </motion.div>
        )}

        {(running || (problem !== null && events.length > 0)) && (
          <div className="turn" ref={released ? newest : undefined}>
            {asking && <p className="turn__question">{asking}</p>}
            {released && asking ? (
              // The answer is checked and out; its summary is still being written.
              <AnswerSheet
                question={asking}
                response={released}
                triggers={triggers}
                events={events}
                times={times}
                reviewer={reviewer}
                pending
              />
            ) : (
              <section className="live panel" aria-label="This question's run">
                <Pipeline events={events} running={running} times={times} />
                <RunSlip events={events} running={running} times={times} />
              </section>
            )}
          </div>
        )}

        <Presence>
          {problem && (
            <motion.div
              key="problem"
              className="problem"
              role="alert"
              initial={{ opacity: 0, y: 8 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0 }}
            >
              <p>
                <strong>{problem.title}.</strong> {problem.detail}
              </p>
              {problem.requestId && <p className="quiet">Request ID: {problem.requestId}</p>}
            </motion.div>
          )}
        </Presence>
        <div ref={end} className="thread__end" />
      </div>

      {!fresh && composer}
    </div>
  );
}
