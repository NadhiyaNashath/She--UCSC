// The console's view of authority data. These are provisional UI models, not an agreed FastAPI contract.
// Optional fields are the ones the backend stubs do not return yet; the UI shows them as "not provided".
// There is deliberately no field for report text, agent traces, coordinates of a report or an account id.

export const severities = ['low', 'medium', 'high', 'unknown'] as const
// 'unknown' means not enough information. It is never shown or sorted as "low".
export type Severity = (typeof severities)[number]

// 'hold' is the orchestrator's default decision; the officer still has to look at the case.
export type CaseStatus = 'pending' | 'hold' | 'info_requested' | 'confirmed' | 'dismissed'

export const officerDecisions = ['confirm', 'dismiss', 'request_info'] as const
export type OfficerDecision = (typeof officerDecisions)[number]

export type EscalationReason = 'high_severity' | 'disputed'

export type IncidentType =
  | 'verbal_harassment' | 'following' | 'physical_assault' | 'theft'
  | 'unsafe_conditions' | 'transport_issue' | 'other' | 'unknown'

export type ReportLanguage = 'si' | 'ta' | 'en' | 'si_en' | 'ta_en' | 'unknown'
export type TimePeriod = 'morning' | 'afternoon' | 'evening' | 'night' | 'late_night' | 'unknown'

// A district or a ~1 km grid cell id. District-only reports are never given a point.
export type CaseArea =
  | { kind: 'district'; districtId: string }
  | { kind: 'coarse_point'; gridId: string; districtId?: string }

// Identity exists only while the reporter's consent is current, resolved by the backend at view time.
export type ReporterIdentity = { state: 'anonymous' } | { state: 'shared'; name: string; email: string }

export interface CaseScope {
  country: string
  region: string
}

// Generated text in other interface languages. The plain fields are English and are the fallback. The current
// backend sends none of these.
export type Translations<Text> = Partial<Record<'si' | 'ta', Text>>
export interface CaseText { summary: string; evidenceNote?: string }
export interface ActionText { reason: string; officer?: string }

export interface AuthorityCase extends CaseScope {
  id: string
  status: CaseStatus
  summary: string
  incidentType?: IncidentType
  severity?: Severity
  evidenceNote?: string
  escalationReasons?: EscalationReason[]
  area?: CaseArea
  period?: TimePeriod
  incidentDate?: string
  receivedAt?: string
  language?: ReportLanguage
  identity?: ReporterIdentity
  translations?: Translations<CaseText>
}

export interface AuthorityAction extends CaseScope {
  id: string
  caseId: string
  reason: string
  decision?: OfficerDecision
  officer?: string
  recordedAt?: string
  // Only for generated or sample text. What an officer types is shown exactly as typed.
  translations?: Translations<ActionText>
}

export interface HotspotCell extends CaseScope {
  cellId: string
  reportCount: number
  // Centre of the published grid cell, never the position of a report.
  centre?: { lat: number; lng: number }
  gridSizeKm?: number
  districtId?: string
}

export interface Tally<Key extends string> {
  key: Key
  count: number
}

// What was reported in one cell, as counts over all its reports. Deliberately no per-report rows, text, dates
// or type-by-time cross-table: only cases sent to a person can be opened one by one.
export interface CellDetail {
  cellId: string
  reportCount: number
  incidentTypes: Tally<IncidentType>[]
  periods: Tally<TimePeriod>[]
}

export interface DistrictTotal {
  districtId: string
  // null means below the three-report minimum: "not enough data".
  reportCount: number | null
}

export interface HotspotOverview {
  cells: HotspotCell[]
  // null when the data source does not provide district totals.
  districtTotals: DistrictTotal[] | null
}

// 'stub' is true when the records are fictional placeholders.
export interface Listing<T> {
  items: T[]
  stub: boolean
}

export interface ActionInput {
  decision: OfficerDecision
  reason: string
}

export const MIN_HOTSPOT_REPORTS = 3
export const MAX_REASON_LENGTH = 1000

export interface AuthoritySource {
  mode: 'mock' | 'api'
  // False when the backend has no field for the decision, so only the reason is sent. The UI must say so.
  sendsDecision: boolean
  listCases(): Promise<Listing<AuthorityCase>>
  getCase(id: string): Promise<AuthorityCase>
  recordAction(target: AuthorityCase, input: ActionInput): Promise<{ action: AuthorityAction; stored: boolean }>
  getHotspots(): Promise<HotspotOverview & { stub: boolean }>
  // null when the data source does not provide a breakdown.
  getCellDetail(cellId: string): Promise<CellDetail | null>
  listActions(): Promise<Listing<AuthorityAction>>
}

// A decided case offers no further actions. Reopening a case is not an agreed workflow.
export const isClosed = (status: CaseStatus) => status === 'confirmed' || status === 'dismissed'
