// Friendly names for the contract's types. schema.ts is generated from
// docs/openapi.json (npm run api:generate); nothing here is written by hand twice.
import type { components } from "./schema";

type Schemas = components["schemas"];

export type Role = Schemas["Role"];
export type Route = Schemas["Route"];
export type RiskLevel = Schemas["RiskLevel"];
export type QueryRequest = Schemas["QueryRequest"];
export type QueryResponse = Schemas["QueryResponse"];
export type Citation = Schemas["Citation"];
export type DataProvenance = Schemas["DataProvenance"];
export type EscalationTicket = Schemas["EscalationTicket"];
export type TicketStatus = Schemas["TicketStatus"];
export type DecisionRequest = Schemas["DecisionRequest"];
export type TriggerRule = Schemas["TriggerRule"];
export type ReadinessStatus = Schemas["ReadinessStatus"];
export type VersionInfo = Schemas["VersionInfo"];
export type ProblemDetail = Schemas["ProblemDetail"];
export type LoginRequest = Schemas["LoginRequest"];
export type TokenResponse = Schemas["TokenResponse"];
export type LoginConfig = Schemas["LoginConfig"];
export type Auth0Config = Schemas["Auth0Config"];
export type CallerInfo = Schemas["CallerInfo"];

/** One step of a question's run, as the stream sends it. */
export type QueryEvent =
  | Schemas["Received"]
  | Schemas["Routed"]
  | Schemas["EvidenceFound"]
  | Schemas["Drafted"]
  | Schemas["Verified"]
  | Schemas["Escalated"]
  | Schemas["Answered"]
  | Schemas["Failed"];
