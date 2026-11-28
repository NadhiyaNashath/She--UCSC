// The console's view of authority data. apiSource.ts maps the backend contract (project/docs/authority-api.md)
// onto these models; optional fields are ones a source may not provide, shown as "not provided".
// There is deliberately no field for report text, agent traces, coordinates of a report or an account id.
// The case vocabulary is the incident-analysis worker's (report_cases and report_analyses, migrations 006/007),
// the same one the mobile app's reports produce.

export const severities = ['low', 'medium', 'high', 'unknown'] as const
// 'unknown' means not enough information. It is never shown or sorted as "low".
export type Severity = (typeof severities)[number]

// report_cases.state. 'in_review' exists in storage; nothing sets it yet.
export type CaseStatus = 'open' | 'in_review' | 'info_requested' | 'confirmed' | 'dismissed'
export type CasePriority = 'high' | 'standard'

export const officerDecisions = ['confirm', 'dismiss', 'request_info'] as const
export type OfficerDecision = (typeof officerDecisions)[number]

// Why the decision rules sent the report to a person.
export type CaseReason =
  | 'high_severity' | 'red_flag' | 'low_confidence' | 'unknown_severity' | 'analysis_failed' | 'reviewer_disagreement'

// The analysis did not finish ('failed') for some cases. A person still reviews them, without a summary.
export type AnalysisState = 'pending' | 'completed' | 'failed'

export type IncidentType =
  | 'verbal_harassment' | 'physical_harassment' | 'stalking' | 'indecent_exposure' | 'sexual_assault'
  | 'assault' | 'threat' | 'theft' | 'unsafe_environment' | 'other' | 'unknown'

export type RedFlag =
  | 'sexual_violence' | 'weapon' | 'injury' | 'threat_to_life' | 'minor_involved' | 'repeated_offender' | 'in_danger_now'

export type MissingDetail = 'time' | 'location' | 'offender_description' | 'what_happened' | 'witnesses'

export type ReportSubject = 'me' | 'someone_else'
export type ReportLanguage = 'si' | 'ta' | 'en' | 'si_en' | 'ta_en' | 'unknown'
export type TimePeriod = 'morning' | 'afternoon' | 'evening' | 'night' | 'late_night' | 'unknown'

// A district or a ~1 km grid cell id. District-only reports are never given a point.
export type CaseArea =
  | { kind: 'district'; districtId: string }
  // centre: the ~1 km grid cell's centre, shared by every report in the cell. Never the report's own position.
  | { kind: 'coarse_point'; gridId: string; districtId?: string; centre?: { lat: number; lng: number } }

// Identity exists only while the reporter's consent is current, resolved by the backend at view time.
// The name is optional: an account may have none.
export type ReporterIdentity = { state: 'anonymous' } | { state: 'shared'; name?: string; email: string }

export interface CaseScope {
  country: string
  region: string
}

// 'mine': the officer's own regions (the default). 'all': every region of the officer's country, read-only
// outside their own regions.
export type ViewScope = 'mine' | 'all'

// Text in other interface languages, for sample data only: the analysis writes an English summary.
export type Translations<Text> = Partial<Record<'si' | 'ta', Text>>
export interface CaseText { summary: string }
export interface ActionText { reason: string; officer?: string }

export interface AuthorityCase extends CaseScope {
  id: string
  // The code the reporter was given. People read and quote it; links use the id.
  referenceCode?: string
  status: CaseStatus
  priority?: CasePriority
  reason?: CaseReason
  analysis?: AnalysisState
  // AI analysis, English. Absent when the analysis failed.
  summary?: string
  incidentType?: IncidentType
  severity?: Severity
  // 0 to 1. Shown as a band, never as a percentage.
  confidence?: number
  redFlags?: RedFlag[]
  missingDetails?: MissingDetail[]
  subject?: ReportSubject
  area?: CaseArea
  period?: TimePeriod
  incidentDate?: string
  receivedAt?: string
  language?: ReportLanguage
  identity?: ReporterIdentity
  translations?: Translations<CaseText>
  // False for a case outside the officer's own regions: view only, and never the reporter's identity.
  inJurisdiction?: boolean
}

export interface AuthorityAction extends CaseScope {
  id: string
  caseId: string
  referenceCode?: string
  reason: string
  decision?: OfficerDecision
  officer?: string
  recordedAt?: string
  // Only for sample text. What an officer types is shown exactly as typed.
  translations?: Translations<ActionText>
}

// A published hotspot area: the same areas the mobile app's Safety Map shows travellers. Neighbouring ~1 km
// cells with at least three reports, never the position of a report.
export interface HotspotArea extends CaseScope {
  id: string
  reportCount: number
  centre: { lat: number; lng: number }
  radiusM: number
  // 0 to 1: recency, seriousness and confidence weighted, relative to the busiest area. Drives shading only.
  intensity: number
  // Most common codes from the hotspot clustering (the mobile app's vocabulary). Empty when not recorded.
  incidentCategories: string[]
  safetyConcerns: string[]
  inJurisdiction?: boolean
}

export interface DistrictTotal {
  districtId: string
  region?: string
  inJurisdiction?: boolean
  // null means below the three-report minimum: "not enough data".
  reportCount: number | null
}

export interface HotspotOverview {
  areas: HotspotArea[]
  // null when the data source does not provide district totals.
  districtTotals: DistrictTotal[] | null
  // The period the areas cover.
  windowDays?: number
}

// 'stub' is true when the records are fictional placeholders. 'truncated' means more exist than were loaded.
export interface Listing<T> {
  items: T[]
  stub: boolean
  truncated?: boolean
}

export interface ActionInput {
  decision: OfficerDecision
  reason: string
  // One per reviewed action, reused if the same action is sent again, so a retry cannot record it twice.
  idempotencyKey: string
}

export const MIN_HOTSPOT_REPORTS = 3
export const MAX_REASON_LENGTH = 1000
// Lists are loaded page by page up to this many items.
export const MAX_LIST_ITEMS = 500

export interface AuthoritySource {
  mode: 'mock' | 'api'
  listCases(scope?: ViewScope): Promise<Listing<AuthorityCase>>
  getCase(id: string): Promise<AuthorityCase>
  recordAction(target: AuthorityCase, input: ActionInput): Promise<{ action: AuthorityAction; stored: boolean }>
  getHotspots(scope?: ViewScope): Promise<HotspotOverview & { stub: boolean }>
  listActions(): Promise<Listing<AuthorityAction>>
  // One case's own history, newest first.
  caseHistory(caseId: string): Promise<AuthorityAction[]>
}

// A decided case offers no further actions. Reopening a case is not an agreed workflow.
export const isClosed = (status: CaseStatus) => status === 'confirmed' || status === 'dismissed'
