"use client";

/**
 * FRIIS's architecture in one picture: the five layers a question passes through, and the
 * services each reaches. Cobalt is code and violet is the model, as everywhere else.
 */
type Layer = { name: string; boxes: { title: string; says: string; model?: boolean }[]; down?: string };

/** What the picture says in figures: read from the running configuration, never written here. */
export type ArchitectureFigures = {
  operations: number;
  modelCalls: number;
  costUsd: number;
  hardStopS: number;
  /** The policy chunks stored; unknown until the Data tab's read has answered. */
  chunks: number | null;
};

const layers = (figures: ArchitectureFigures): Layer[] => [
  {
    name: "The reader",
    boxes: [{ title: "Browser", says: "React on Next.js, served as static files" }],
    down: "HTTPS: JSON, and server-sent events for the answer as it is made",
  },
  {
    name: "1. API",
    boxes: [
      { title: "nginx", says: "One address: the pages, and the API's paths passed on" },
      { title: "FastAPI", says: "Request ID, login, one error shape, " + figures.operations + " operations" },
      { title: "Auth0", says: "Logs the user in; FRIIS checks each token with its public keys" },
    ],
    down: "the question, the caller's role and their own portfolios",
  },
  {
    name: "2. Service",
    boxes: [
      {
        title: "QueryService",
        says:
          "One bounded run: " +
          figures.modelCalls +
          " model calls, $" +
          figures.costUsd.toFixed(2) +
          ", " +
          figures.hardStopS +
          " seconds; anything else goes to a person",
      },
    ],
    down: "one run of the graph",
  },
  {
    name: "3. Agents",
    boxes: [
      { title: "Guard", says: "Refuses injection and advice requests, in code" },
      { title: "A2 plans", says: "GPT-5 Mini names the specialists; the rules set the floor", model: true },
      { title: "A1 supervises", says: "Sends out A3 with A4, then A5 with A6" },
      { title: "A8 checks", says: "Every number has a source, or the draft is not released" },
      { title: "A7 escalates", says: "Triggers E1 to E9 open a ticket for a person" },
    ],
    down: "each specialist uses two or three tools",
  },
  {
    name: "4. Tools",
    boxes: [
      { title: "Hybrid search", says: "Vectors and keywords, fused; one clause per section" },
      { title: "SQL templates", says: "Allow-listed, read-only; the model never writes SQL" },
      { title: "Risk rules", says: "Tier, limit check and approval level, computed" },
    ],
    down: "connections kept open; nothing is cached",
  },
  {
    name: "5. Services",
    boxes: [
      { title: "PostgreSQL on Neon", says: "Portfolio data, chunk text, tickets, the audit log" },
      {
        title: "Astra DB",
        says: figures.chunks ? "One vector for each of the " + figures.chunks + " chunks" : "One vector for each chunk",
      },
      { title: "Azure OpenAI", says: "GPT-5 Mini and text-embedding-3-small", model: true },
      { title: "Langfuse and Prometheus", says: "Every step as a trace, a log line and a metric" },
    ],
  },
];

export function ArchitectureDiagram({ figures }: { figures: ArchitectureFigures }) {
  return (
    <div className="architecture">
      {layers(figures).map((layer) => (
        <div key={layer.name} className="architecture__layer">
          <h3>{layer.name}</h3>
          <div className="architecture__boxes">
            {layer.boxes.map((box) => (
              <div key={box.title} className={`architecture__box${box.model ? " architecture__box--model" : ""}`}>
                <strong>{box.title}</strong>
                <span>{box.says}</span>
              </div>
            ))}
          </div>
          {layer.down && (
            <p className="architecture__down" aria-hidden="true">
              ↓ {layer.down}
            </p>
          )}
        </div>
      ))}
      <p className="quiet">
        <span className="chip chip--code">Code</span> <span className="chip chip--model">GPT-5 Mini</span> The model
        plans and summarises. Every number, tier, limit and trigger is code.
      </p>
    </div>
  );
}
