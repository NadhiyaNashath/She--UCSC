// Fictional sample data for mock mode. None of these describe a real report, person or officer, and the
// grid cells are invented so the screens can be reviewed. Summaries stand in for AI-generated case summaries.
import type { AuthorityAction, AuthorityCase, CellDetail, DistrictTotal, HotspotCell } from './types'

const scope = { country: 'lk', region: 'sample-region' }

export const sampleCases: AuthorityCase[] = [
  {
    ...scope, id: 'SAMPLE-1042', status: 'pending', incidentType: 'physical_assault', severity: 'high',
    escalationReasons: ['high_severity'],
    summary: 'The report describes unwanted physical contact by a stranger near a bus stop. The reporter says they moved away and other people were nearby.',
    evidenceNote: 'One report with a clear account. No matching reports were found for this area and time, so nothing else corroborates it yet.',
    area: { kind: 'coarse_point', gridId: 'sample-cell-colombo-01', districtId: 'colombo' },
    period: 'evening', incidentDate: '2026-11-24', receivedAt: '2026-11-24T14:12:00Z', language: 'si_en',
    identity: { state: 'anonymous' },
  },
  {
    ...scope, id: 'SAMPLE-1047', status: 'pending', incidentType: 'following', severity: 'high',
    escalationReasons: ['high_severity'],
    summary: 'The report says the reporter was followed on foot for several streets after leaving a station, and that this has happened before.',
    evidenceNote: 'Details are consistent. Two earlier reports in the same grid cell describe being followed; they may or may not concern the same events.',
    area: { kind: 'coarse_point', gridId: 'sample-cell-kandy-01', districtId: 'kandy' },
    period: 'night', incidentDate: '2026-11-25', receivedAt: '2026-11-25T17:40:00Z', language: 'en',
    identity: { state: 'shared', name: 'Sample Reporter', email: 'reporter@example.invalid' },
  },
  {
    ...scope, id: 'SAMPLE-1039', status: 'pending', incidentType: 'verbal_harassment', severity: 'medium',
    escalationReasons: ['disputed'],
    summary: 'The report describes repeated sexual comments from a group at a roadside waiting area.',
    evidenceNote: 'Disputed: very similar wording appears in two other reports sent close together. This can mean duplicates, or several people describing one event.',
    area: { kind: 'district', districtId: 'gampaha' },
    period: 'morning', receivedAt: '2026-11-23T03:05:00Z', language: 'ta_en',
    identity: { state: 'anonymous' },
  },
  {
    ...scope, id: 'SAMPLE-1051', status: 'pending', incidentType: 'unknown', severity: 'unknown',
    escalationReasons: ['disputed'],
    summary: 'The report says something happened on a bus that made the reporter feel threatened. It does not say what was done or when.',
    evidenceNote: 'Not enough information to estimate seriousness. The incident analysis and integrity checks did not agree after one revision.',
    area: { kind: 'district', districtId: 'galle' },
    period: 'unknown', receivedAt: '2026-11-26T01:20:00Z', language: 'ta',
    identity: { state: 'anonymous' },
  },
  {
    ...scope, id: 'SAMPLE-1031', status: 'info_requested', incidentType: 'theft', severity: 'high',
    escalationReasons: ['high_severity'],
    summary: 'The report describes a bag being snatched by someone on a motorcycle, with the reporter pulled to the ground.',
    evidenceNote: 'The account is clear, but the time of day is missing.',
    area: { kind: 'coarse_point', gridId: 'sample-cell-colombo-02', districtId: 'colombo' },
    period: 'unknown', receivedAt: '2026-11-21T09:30:00Z', language: 'si',
    identity: { state: 'anonymous' },
  },
  {
    ...scope, id: 'SAMPLE-1024', status: 'confirmed', incidentType: 'physical_assault', severity: 'high',
    escalationReasons: ['high_severity'],
    summary: 'The report describes a threat of physical harm on an unlit footpath.',
    evidenceNote: 'Consistent account, supported by other reports about poor lighting in the same grid cell.',
    area: { kind: 'coarse_point', gridId: 'sample-cell-galle-01', districtId: 'galle' },
    period: 'late_night', incidentDate: '2026-11-18', receivedAt: '2026-11-19T02:15:00Z', language: 'en',
    identity: { state: 'anonymous' },
  },
]

export const sampleActions: AuthorityAction[] = [
  {
    ...scope, id: 'SAMPLE-ACT-2', caseId: 'SAMPLE-1031', decision: 'request_info',
    reason: 'Sample reason: the time of day is needed before this can be assessed.',
    officer: 'Sample officer', recordedAt: '2026-11-22T04:45:00Z',
  },
  {
    ...scope, id: 'SAMPLE-ACT-1', caseId: 'SAMPLE-1024', decision: 'confirm',
    reason: 'Sample reason: the account is consistent with the other evidence for this area.',
    officer: 'Sample officer', recordedAt: '2026-11-20T08:10:00Z',
  },
]

export const sampleCells: HotspotCell[] = [
  { ...scope, cellId: 'sample-cell-colombo-01', districtId: 'colombo', centre: { lat: 6.9335, lng: 79.8505 }, gridSizeKm: 1, reportCount: 14 },
  { ...scope, cellId: 'sample-cell-colombo-02', districtId: 'colombo', centre: { lat: 6.8935, lng: 79.8765 }, gridSizeKm: 1, reportCount: 7 },
  { ...scope, cellId: 'sample-cell-kandy-01', districtId: 'kandy', centre: { lat: 7.2905, lng: 80.6335 }, gridSizeKm: 1, reportCount: 6 },
  { ...scope, cellId: 'sample-cell-galle-01', districtId: 'galle', centre: { lat: 6.0325, lng: 80.2175 }, gridSizeKm: 1, reportCount: 4 },
  { ...scope, cellId: 'sample-cell-jaffna-01', districtId: 'jaffna', centre: { lat: 9.6645, lng: 80.0165 }, gridSizeKm: 1, reportCount: 3 },
]

// Each list adds up to its cell's report count and covers the sample cases in that cell.
export const sampleCellDetails: Record<string, Pick<CellDetail, 'incidentTypes' | 'periods'>> = {
  'sample-cell-colombo-01': {
    incidentTypes: [
      { key: 'verbal_harassment', count: 6 }, { key: 'following', count: 3 }, { key: 'transport_issue', count: 2 },
      { key: 'unsafe_conditions', count: 2 }, { key: 'physical_assault', count: 1 },
    ],
    periods: [{ key: 'evening', count: 7 }, { key: 'night', count: 4 }, { key: 'afternoon', count: 2 }, { key: 'unknown', count: 1 }],
  },
  'sample-cell-colombo-02': {
    incidentTypes: [{ key: 'transport_issue', count: 3 }, { key: 'theft', count: 2 }, { key: 'verbal_harassment', count: 2 }],
    periods: [{ key: 'morning', count: 3 }, { key: 'evening', count: 2 }, { key: 'unknown', count: 2 }],
  },
  'sample-cell-kandy-01': {
    incidentTypes: [{ key: 'following', count: 3 }, { key: 'verbal_harassment', count: 2 }, { key: 'unsafe_conditions', count: 1 }],
    periods: [{ key: 'night', count: 4 }, { key: 'evening', count: 2 }],
  },
  'sample-cell-galle-01': {
    incidentTypes: [{ key: 'unsafe_conditions', count: 3 }, { key: 'physical_assault', count: 1 }],
    periods: [{ key: 'late_night', count: 2 }, { key: 'night', count: 2 }],
  },
  'sample-cell-jaffna-01': {
    incidentTypes: [{ key: 'verbal_harassment', count: 2 }, { key: 'other', count: 1 }],
    periods: [{ key: 'afternoon', count: 2 }, { key: 'unknown', count: 1 }],
  },
}

// District-level totals come from district-only reports. They are listed, never plotted.
export const sampleDistrictTotals: DistrictTotal[] = [
  { districtId: 'gampaha', reportCount: 9 },
  { districtId: 'galle', reportCount: 4 },
  { districtId: 'kurunegala', reportCount: null },
]
