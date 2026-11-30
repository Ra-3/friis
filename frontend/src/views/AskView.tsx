"use client";

import { type CSSProperties, type FormEvent, type KeyboardEvent, useEffect, useRef, useState } from "react";

import { type Api, ApiProblem } from "../api/client";
import type {
  Effort,
  FollowUp,
  PlanPreview,
  QueryEvent,
  QueryResponse,
  Role,
  SpecialistName,
  TriggerRule,
} from "../api/types";
import { AnswerSheet, stateOf } from "../components/AnswerSheet";
import { DocumentsLine } from "../components/DocumentsLine";
import { Icon } from "../components/Icon";
import { Pipeline } from "../components/Pipeline";
import { PlanReview } from "../components/PlanReview";
import { RunSlip } from "../components/RunSlip";
import { REVIEWERS } from "../roles";
import { remember, useRemembered } from "../storage";
import { SUGGESTIONS } from "../suggestions";
import { EASE_OUT, m, Overlay, Presence } from "../ui/motion";

/** Where the browser keeps the reader's choice to see a plan before it runs. */
const REVIEW_FIRST = "friis.ask.review";
/** And how hard they ask the model to reason: "orchestrator,specialists". */
const REASONING = "friis.ask.reasoning";
const EFFORTS: Effort[] = ["minimal", "low", "medium"];

/** The remembered levels; anything unreadable is the default, minimal. */
function reasoningOf(kept: string | null): { orchestrator: Effort; specialists: Effort } {
  const [orchestrator, specialists] = (kept ?? "").split(",") as Effort[];
  return {
    orchestrator: EFFORTS.includes(orchestrator as Effort) ? (orchestrator as Effort) : "minimal",
    specialists: EFFORTS.includes(specialists as Effort) ? (specialists as Effort) : "minimal",
  };
}

/** The longest question the API accepts, and where the box starts counting down. */
const LONGEST = 2000;
const COUNT_FROM = 1600;

/** A conversation: its thread at the API, and what was asked and answered in it. */
export interface Conversation {
  thread: string;
  exchanges: Exchange[];
}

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
  recall,
  keep,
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
  /** The conversation this reader left here, and where it is kept while they are on
      another screen: the way to the documents leads off this one. */
  recall?: () => Conversation | null;
  keep?: (conversation: Conversation) => void;
}) {
  const [left] = useState(() => recall?.() ?? null);
  const [question, setQuestion] = useState(prefill ?? "");
  const [taken, setTaken] = useState(prefill);
  const [asking, setAsking] = useState<string | null>(null); // the question being answered
  const [events, setEvents] = useState<QueryEvent[]>([]);
  const [times, setTimes] = useState<number[]>([]);
  // The checked answer, sent ahead of its summary: shown at once, completed when it ends.
  const [released, setReleased] = useState<QueryResponse | null>(null);
  const [problem, setProblem] = useState<ApiProblem | null>(null);
  const [exchanges, setExchanges] = useState<Exchange[]>(left?.exchanges ?? []);
  const [open, setOpen] = useState<Set<number>>(new Set()); // earlier answers shown in full
  const [triggers, setTriggers] = useState<TriggerRule[]>([]);
  // Review first: the plan is shown and nothing runs until the reader says so. Off is
  // auto mode: the question runs as soon as it is asked.
  const reviewing = useRemembered(REVIEW_FIRST) === "on";
  // How hard the model is asked to reason, for each side of a run. Minimal is the
  // default and what every measured figure used.
  const reasoning = reasoningOf(useRemembered(REASONING));
  const raised = reasoning.orchestrator !== "minimal" || reasoning.specialists !== "minimal";
  const [plan, setPlan] = useState<PlanPreview | null>(null);
  const [planning, setPlanning] = useState(false);
  const [also, setAlso] = useState<SpecialistName[]>([]); // specialists the reader added
  const thread = useRef(left?.thread ?? newThread()); // one conversation, so follow-ups share memory
  const end = useRef<HTMLDivElement>(null);
  const newest = useRef<HTMLDivElement>(null);
  const planned = useRef<HTMLDivElement>(null); // the plan card, while one is shown
  const shown = useRef(false); // whether this question's answer was scrolled to already
  const box = useRef<HTMLTextAreaElement>(null);
  // Once there is a conversation the question box is a popup at the corner of the
  // window, closed until it is asked for: the page is the answer's.
  const [boxOpen, setBoxOpen] = useState(false);
  const opener = useRef<HTMLButtonElement>(null); // the corner button that opens it
  const running = asking !== null;

  // A new prefill replaces what is in the box; the same one twice is taken once.
  if (prefill !== taken) {
    setTaken(prefill);
    if (prefill) {
      setQuestion(prefill);
      setBoxOpen(true); // in a conversation the box has to be opened to be seen
    }
  }
  useEffect(() => {
    if (!prefill) return;
    onPrefilled?.();
    box.current?.focus();
  }, [prefill, onPrefilled]);

  useEffect(() => {
    keep?.({ thread: thread.current, exchanges });
  }, [keep, exchanges]);

  useEffect(() => {
    // Opening the popup puts the reader in the box.
    if (boxOpen) box.current?.focus();
  }, [boxOpen]);

  useEffect(() => {
    // What E1 to E9 mean. Without it the answer still shows the trigger IDs.
    api.triggers().then(setTriggers, () => undefined);
  }, [api]);

  useEffect(() => {
    // A plan that arrives is read from its top.
    if (plan) planned.current?.scrollIntoView?.({ behavior: "smooth", block: "start" });
  }, [plan]);

  /** Put the reader in the question box, opening it where it is a popup. */
  function toBox() {
    setBoxOpen(true);
    box.current?.focus(); // already on the page: a new conversation's box, or an open popup
  }

  /** Close the popup and leave the reader on the button that opens it again. */
  function closeBox() {
    setBoxOpen(false);
    opener.current?.focus();
  }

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

  /**
   * The specialists of the plan the reader confirmed. They go with the question, because
   * the model is asked again when it runs (nothing is cached) and may name fewer: a run
   * does at least what was shown. A plan only grows, so it may still do more.
   */
  function confirmed(shown: PlanPreview): SpecialistName[] {
    return (shown.specialists ?? []).filter((one) => one.runs).map((one) => one.specialist);
  }

  /** Show how FRIIS reads the question and what a run would do. Nothing runs. */
  async function preview(asked: string, extra: SpecialistName[]) {
    setPlanning(true);
    setProblem(null);
    try {
      setPlan(await api.plan({ question: asked, also: extra, reasoning }, role));
      setAlso(extra);
    } catch (caught) {
      setProblem(caught instanceof ApiProblem ? caught : new ApiProblem("Something went wrong", null));
    } finally {
      setPlanning(false);
    }
  }

  async function ask(event?: FormEvent) {
    event?.preventDefault();
    const asked = question.trim();
    if (asked.length < 3 || running || planning) return;
    setBoxOpen(false); // the plan, the run and the answer are not to be covered
    if (reviewing) await preview(asked, []);
    else await run(asked, []);
  }

  /** Picking a follow-up's option is saying it: it joins the question, and the plan is read again. */
  function answer(followUp: FollowUp, option: string) {
    if (!plan) return;
    const said = `${plan.question} ${followUp.phrase.replace("{option}", option)}`;
    setQuestion(said);
    void preview(said, also);
  }

  async function run(asked: string, extra: SpecialistName[]) {
    setPlan(null);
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
        { question: asked, thread_id: thread.current, also: extra, reasoning },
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
    setBoxOpen(false);
    setPlan(null);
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
  const fresh = exchanges.length === 0 && !running && plan === null;
  const reviewer = REVIEWERS.has(role);

  // One question box. On a new conversation it sits under the heading, where the eye
  // is. Once there is a conversation it is a popup at the corner of the window, opened
  // and closed by one button, so it never lies over an answer. What is typed is kept in
  // this view, so it is still there when the popup is opened again.
  const composer = (
    <form
      key="composer"
      className={`composer${running ? " composer--busy" : ""}${fresh ? " composer--first" : " composer--popup"}`}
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
      <fieldset className="composer__reasoning">
        <legend>Reasoning</legend>
        {(["orchestrator", "specialists"] as const).map((side) => (
          <label key={side}>
            <span>{side === "orchestrator" ? "Orchestrator" : "Specialists"}</span>
            <input
              type="range"
              min={0}
              max={EFFORTS.length - 1}
              step={1}
              value={EFFORTS.indexOf(reasoning[side])}
              aria-valuetext={reasoning[side]}
              onChange={(change) => {
                const next = { ...reasoning, [side]: EFFORTS[Number(change.target.value)] ?? "minimal" };
                remember(REASONING, `${next.orchestrator},${next.specialists}`);
              }}
            />
            <output>{reasoning[side]}</output>
          </label>
        ))}
        {raised && (
          <span className="quiet">
            Above minimal an answer costs more and takes longer. Every measured figure is for
            minimal. The plan is always made at minimal: the orchestrator&apos;s setting reaches the
            summary and its check, and a specialist asks the model only to reword a weak search (A3)
            or to pick a query no rule names (A4).
          </span>
        )}
      </fieldset>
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
        <label className="composer__review">
          <input
            type="checkbox"
            checked={reviewing}
            onChange={(change) => {
              remember(REVIEW_FIRST, change.target.checked ? "on" : "off");
              if (!change.target.checked) setPlan(null);
            }}
          />
          Review the plan first
        </label>
        <button
          type="submit"
          className="button"
          disabled={running || planning || question.trim().length < 3}
        >
          {running || planning ? <span className="spinner" aria-hidden="true" /> : <Icon name="send" size={16} />}
          {running ? "Asking…" : planning ? "Planning…" : reviewing ? "See the plan" : "Ask FRIIS"}
        </button>
      </div>
      {/* What FRIIS searches, and the way to the screen that lists it and adds to it
          (ADR-020). It draws nothing unless uploads are switched on at the API. */}
      <DocumentsLine api={api} role={role} />
    </form>
  );

  return (
    <div className={`view view--ask${fresh ? "" : " view--talking"}`}>
      <header className={`view__head ${fresh ? "view__head--hero" : "view__head--small"}`}>
        <div>
          <h1>Ask about portfolio risk or investment policy</h1>
          <p className="lede">
            FRIIS answers from its policy documents and the portfolio database, and cites both.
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
          <m.div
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
          </m.div>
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

        {plan && !running && (
          <div className="turn" ref={planned}>
            <p className="turn__question">{plan.question}</p>
            <PlanReview
              plan={plan}
              busy={planning}
              onRun={() => void run(plan.question, confirmed(plan))}
              onCancel={() => {
                setPlan(null);
                toBox();
              }}
              onAdd={(specialist) => void preview(plan.question, [...also, specialist])}
              onAnswer={answer}
            />
          </div>
        )}

        <Presence>
          {problem && (
            <m.div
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
            </m.div>
          )}
        </Presence>
        {latest && !running && plan === null && (
          // Where the answer ends, the way to the next question: the box itself is
          // closed, at the corner.
          <p className="thread__next">
            <button type="button" className="link" onClick={toBox}>
              <Icon name="question" size={18} />
              Ask another question
            </button>
          </p>
        )}
        <div ref={end} className="thread__end" />
      </div>

      {!fresh && (
        // Drawn at the end of the document, like everything else that sits over the
        // window: nothing the screen does to itself can move it from its corner.
        <Overlay>
          <div className="asker">
            <Presence>
              {boxOpen && (
                <m.div
                  key="box"
                  id="ask-box"
                  className="asker__box"
                  role="dialog"
                  aria-label="Ask a question"
                  initial={{ opacity: 0, y: 14, scale: 0.97 }}
                  animate={{ opacity: 1, y: 0, scale: 1 }}
                  exit={{ opacity: 0, y: 8, scale: 0.98 }}
                  transition={{ duration: 0.24, ease: EASE_OUT }}
                  onKeyDown={(event) => {
                    if (event.key === "Escape") closeBox();
                  }}
                >
                  {composer}
                </m.div>
              )}
            </Presence>
            <button
              ref={opener}
              id="ask-open"
              type="button"
              className={`asker__open${boxOpen ? " asker__open--on" : ""}`}
              aria-expanded={boxOpen}
              aria-controls={boxOpen ? "ask-box" : undefined}
              aria-label={boxOpen ? "Close the question box" : "Ask a question"}
              title={boxOpen ? "Close" : "Ask a question ( / )"}
              onClick={() => (boxOpen ? closeBox() : setBoxOpen(true))}
            >
              <Icon name={boxOpen ? "close" : "question"} size={26} />
            </button>
          </div>
        </Overlay>
      )}
    </div>
  );
}
