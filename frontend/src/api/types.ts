// Friendly names for the contract's types. schema.ts is generated from
// docs/openapi.json (npm run api:generate); nothing here is written by hand twice.
import type { components } from "./schema";

type Schemas = components["schemas"];

export type Role = Schemas["Role"];
export type Route = Schemas["Route"];
export type QueryRequest = Schemas["QueryRequest"];
export type QueryResponse = Schemas["QueryResponse"];
/** The plan of a question, before it runs (POST /api/v1/queries/plan). */
export type PlanPreview = Schemas["PlanPreview"];
export type PlannedSpecialist = Schemas["PlannedSpecialist"];
export type FollowUp = Schemas["FollowUp"];
/** One of the four specialists, by the name the plan gives it. */
export type SpecialistName = PlannedSpecialist["specialist"];
export type Summary = Schemas["Summary"];
/** A source of an answer: its document, section and page, and how it was found. */
export type Citation = Schemas["Citation"];
/** A document a question searches: one that ships with FRIIS, or an upload (ADR-018). */
export type CorpusDocument = Schemas["CorpusDocument"];
/** Every document the caller's questions search, and whether uploading is switched on. */
export type DocumentCheck = Schemas["DocumentCheck"];
export type DocumentList = Schemas["DocumentList"];
export type DocumentScreening = Schemas["DocumentScreening"];
/** One line of the documents' history, and the newest of them (ADR-020). */
export type DocumentChange = Schemas["DocumentChange"];
export type DocumentChanges = Schemas["DocumentChanges"];
/** One document's passages, as an answer would quote them. */
export type DocumentText = Schemas["DocumentText"];
export type SharedDocument = Schemas["SharedDocument"];
/** An answer's numbers, drawn by code (ADR-017): one of four kinds, told apart by `kind`. */
export type Figure = NonNullable<QueryResponse["figures"]>[number];
export type BarsFigure = Schemas["BarsFigure"];
export type LinesFigure = Schemas["LinesFigure"];
export type ShareFigure = Schemas["ShareFigure"];
export type LadderFigure = Schemas["LadderFigure"];
export type FigureRow = Schemas["FigureRow"];
export type Specialist = Schemas["Planned"]["stages"][number][number];
export type EscalationTicket = Schemas["EscalationTicket"];
export type TicketStatus = Schemas["TicketStatus"];
export type DecisionRequest = Schemas["DecisionRequest"];
export type TriggerRule = Schemas["TriggerRule"];
export type ReadinessStatus = Schemas["ReadinessStatus"];
export type VersionInfo = Schemas["VersionInfo"];
export type ProblemDetail = Schemas["ProblemDetail"];
export type TokenResponse = Schemas["TokenResponse"];
export type LoginConfig = Schemas["LoginConfig"];
export type Auth0Config = Schemas["Auth0Config"];
export type CallerInfo = Schemas["CallerInfo"];
/** One account that asked to get in, as the page behind an email's button shows it. */
export type AccessRequestView = Schemas["AccessRequestView"];
/** What the holder of a link may do about that account. */
export type AccessChoice = Schemas["AccessDecision"]["decision"];
export type OpsSummary = Schemas["OpsSummary"];
export type RequestRow = Schemas["RequestRow"];
export type RequestTrace = Schemas["RequestTrace"];
export type Step = Schemas["Step"];
export type LogLine = Schemas["LogLine"];

/** The Admin page: how FRIIS is configured, and what its database holds. */
export type Configuration = Schemas["Configuration"];
export type ServiceFacts = Schemas["ServiceFacts"];
export type GraphFacts = Schemas["GraphFacts"];
export type AgentCard = Schemas["AgentCard"];
export type SloTarget = Schemas["SloTarget"];
export type OperationAccess = Schemas["OperationAccess"];
export type DataOverview = Schemas["DataOverview"];
/** The ingestion pipeline, stage by stage (POST /api/v1/ingestions). */
export type IngestionReport = Schemas["IngestionReport"];
/** How hard the model is asked to reason, for each side of a run. */
export type Reasoning = Schemas["Reasoning"];
export type Effort = NonNullable<Reasoning["orchestrator"]>;

/**
 * The policy limits the deterministic tools apply (GET /api/v1/policy/limits). The
 * contract leaves this one open (it is config/policy_limits.yaml as it stands), so
 * these are the parts the Admin page reads, each optional: a part the file no longer
 * has is left out of the page, never an error.
 */
export interface PolicyLimits {
  risk_tiers?: {
    source?: string;
    tiers?: { tier: number; min_score: number; max_score: number; level: string; max_position_pct: number }[];
  };
  single_holding?: LimitRule[];
  sector?: LimitRule[];
  drawdown?: { source?: string; max_drawdown_pct?: Record<string, number> };
  approval?: {
    levels?: Record<string, string>;
    by_risk_score?: { source?: string; bands?: { min_score: number; max_score: number; min_amount: number; level: number }[] };
    by_amount?: { source?: string; bands?: { min_amount: number; level: number }[] };
  };
}

/** One limit, as a document states it: per portfolio category, or per sector. */
export interface LimitRule {
  source: string;
  rule: string;
  by_portfolio_category?: Record<string, number>;
  per_sector?: Record<string, number>;
}

/** One line of the live operations feed. */
export type OpsEvent =
  | Schemas["RequestDone"]
  | Schemas["TicketOpened"]
  | Schemas["TicketDecided"]
  | Schemas["SloSnapshot"];

/** One step of a question's run, as the stream sends it. */
export type QueryEvent =
  | Schemas["Received"]
  | Schemas["Routed"]
  | Schemas["Planned"]
  | Schemas["EvidenceFound"]
  | Schemas["Drafted"]
  | Schemas["Verified"]
  | Schemas["Escalated"]
  | Schemas["Released"]
  | Schemas["Summarised"]
  | Schemas["Critiqued"]
  | Schemas["Answered"]
  | Schemas["Failed"];
