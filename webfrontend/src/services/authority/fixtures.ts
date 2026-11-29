// Fictional sample data for mock mode. None of these describe a real report, person or officer, and the
// grid cells and areas are invented so the screens can be reviewed. Summaries stand in for the incident
// analysis's English summary. The vocabulary is the backend's (report_cases and report_analyses).
import type { AuthorityAction, AuthorityCase, DistrictTotal, HotspotArea } from './types'

// The fictional sample officer's own regions. Everything else is visible only in the whole-country view.
export const sampleOfficerRegions = ['western', 'central', 'southern', 'north-western']

const western = { country: 'lk', region: 'western' }
const central = { country: 'lk', region: 'central' }
const southern = { country: 'lk', region: 'southern' }

export const sampleCases: AuthorityCase[] = [
  {
    ...western, id: 'SAMPLE-1042', referenceCode: 'SAMPLE-1042', status: 'open', priority: 'high',
    reason: 'high_severity', analysis: 'completed', incidentType: 'physical_harassment', severity: 'high',
    confidence: 0.78, redFlags: [], missingDetails: ['offender_description'], subject: 'me',
    summary: 'The report describes unwanted physical contact by a stranger near a bus stop. The reporter says they moved away and other people were nearby.',
    area: { kind: 'coarse_point', gridId: 'sample-cell-colombo-01', centre: { lat: 6.9335, lng: 79.8505 }, districtId: 'colombo' },
    period: 'evening', incidentDate: '2026-11-24', receivedAt: '2026-11-24T14:12:00Z', language: 'si_en',
    identity: { state: 'anonymous' },
  },
  {
    ...central, id: 'SAMPLE-1047', referenceCode: 'SAMPLE-1047', status: 'open', priority: 'high',
    reason: 'red_flag', analysis: 'completed', incidentType: 'stalking', severity: 'high',
    confidence: 0.85, redFlags: ['repeated_offender', 'in_danger_now'], missingDetails: [], subject: 'me',
    summary: 'The report says the reporter was followed on foot for several streets after leaving a station, and that this has happened before.',
    area: { kind: 'coarse_point', gridId: 'sample-cell-kandy-01', centre: { lat: 7.2905, lng: 80.6335 }, districtId: 'kandy' },
    period: 'night', incidentDate: '2026-11-25', receivedAt: '2026-11-25T17:40:00Z', language: 'en',
    identity: { state: 'shared', name: 'Sample Reporter', email: 'reporter@example.invalid' },
  },
  {
    ...western, id: 'SAMPLE-1039', referenceCode: 'SAMPLE-1039', status: 'open', priority: 'standard',
    reason: 'reviewer_disagreement', analysis: 'completed', incidentType: 'verbal_harassment', severity: 'medium',
    confidence: 0.64, redFlags: [], missingDetails: ['time'], subject: 'someone_else',
    summary: 'The report describes repeated sexual comments from a group at a roadside waiting area.',
    area: { kind: 'district', districtId: 'gampaha' },
    period: 'morning', receivedAt: '2026-11-23T03:05:00Z', language: 'ta_en',
    identity: { state: 'anonymous' },
  },
  {
    ...southern, id: 'SAMPLE-1051', referenceCode: 'SAMPLE-1051', status: 'open', priority: 'standard',
    reason: 'unknown_severity', analysis: 'completed', incidentType: 'unknown', severity: 'unknown',
    confidence: 0.35, redFlags: [], missingDetails: ['what_happened', 'time'], subject: 'me',
    summary: 'The report says something happened on a bus that made the reporter feel threatened. It does not say what was done or when.',
    area: { kind: 'district', districtId: 'galle' },
    period: 'unknown', receivedAt: '2026-11-26T01:20:00Z', language: 'ta',
    identity: { state: 'anonymous' },
  },
  {
    ...western, id: 'SAMPLE-1055', referenceCode: 'SAMPLE-1055', status: 'open', priority: 'standard',
    reason: 'analysis_failed', analysis: 'failed', redFlags: [], missingDetails: [], subject: 'me',
    area: { kind: 'district', districtId: 'gampaha' },
    period: 'afternoon', receivedAt: '2026-11-26T08:50:00Z', language: 'si',
    identity: { state: 'anonymous' },
  },
  {
    ...western, id: 'SAMPLE-1031', referenceCode: 'SAMPLE-1031', status: 'info_requested', priority: 'high',
    reason: 'red_flag', analysis: 'completed', incidentType: 'theft', severity: 'high',
    confidence: 0.81, redFlags: ['injury'], missingDetails: ['time'], subject: 'me',
    summary: 'The report describes a bag being snatched by someone on a motorcycle, with the reporter pulled to the ground.',
    area: { kind: 'coarse_point', gridId: 'sample-cell-colombo-02', centre: { lat: 6.8935, lng: 79.8765 }, districtId: 'colombo' },
    period: 'unknown', receivedAt: '2026-11-21T09:30:00Z', language: 'si',
    identity: { state: 'anonymous' },
  },
  {
    ...southern, id: 'SAMPLE-1024', referenceCode: 'SAMPLE-1024', status: 'confirmed', priority: 'high',
    reason: 'high_severity', analysis: 'completed', incidentType: 'threat', severity: 'high',
    confidence: 0.9, redFlags: [], missingDetails: [], subject: 'me',
    summary: 'The report describes a threat of physical harm on an unlit footpath.',
    area: { kind: 'coarse_point', gridId: 'sample-cell-galle-01', centre: { lat: 6.0325, lng: 80.2175 }, districtId: 'galle' },
    period: 'late_night', incidentDate: '2026-11-18', receivedAt: '2026-11-19T02:15:00Z', language: 'en',
    identity: { state: 'anonymous' },
  },
  // Outside the sample officer's area: shown only in the whole-country view, read-only.
  {
    country: 'lk', region: 'northern', id: 'SAMPLE-1060', referenceCode: 'SAMPLE-1060', status: 'open', priority: 'high',
    reason: 'high_severity', analysis: 'completed', incidentType: 'assault', severity: 'high',
    confidence: 0.76, redFlags: ['injury'], missingDetails: [], subject: 'someone_else',
    summary: 'The report describes a person being pushed and hit near a market in the evening.',
    area: { kind: 'coarse_point', gridId: 'sample-cell-jaffna-01', centre: { lat: 9.6645, lng: 80.0165 }, districtId: 'jaffna' },
    period: 'evening', incidentDate: '2026-11-26', receivedAt: '2026-11-26T15:05:00Z', language: 'ta',
    identity: { state: 'shared', name: 'Sample Reporter', email: 'reporter@example.invalid' },
  },
  {
    country: 'lk', region: 'eastern', id: 'SAMPLE-1062', referenceCode: 'SAMPLE-1062', status: 'open', priority: 'standard',
    reason: 'low_confidence', analysis: 'completed', incidentType: 'verbal_harassment', severity: 'low',
    confidence: 0.42, redFlags: [], missingDetails: ['location'], subject: 'me',
    summary: 'The report describes rude comments from a passenger on a bus.',
    area: { kind: 'district', districtId: 'batticaloa' },
    period: 'morning', receivedAt: '2026-11-27T04:40:00Z', language: 'ta_en',
    identity: { state: 'anonymous' },
  },
]

export const sampleActions: AuthorityAction[] = [
  {
    ...western, id: 'SAMPLE-ACT-2', caseId: 'SAMPLE-1031', referenceCode: 'SAMPLE-1031', decision: 'request_info',
    reason: 'Sample reason: the time of day is needed before this can be assessed.',
    officer: 'Sample officer', recordedAt: '2026-11-22T04:45:00Z',
  },
  {
    ...southern, id: 'SAMPLE-ACT-1', caseId: 'SAMPLE-1024', referenceCode: 'SAMPLE-1024', decision: 'confirm',
    reason: 'Sample reason: the account is consistent with the other evidence for this area.',
    officer: 'Sample officer', recordedAt: '2026-11-20T08:10:00Z',
  },
]

// Shaped like the hotspots module's published areas (the mobile Safety Map's areas). Codes are the mobile app's.
export const sampleAreas: HotspotArea[] = [
  { ...western, id: 'western/hotspot-1', centre: { lat: 6.9335, lng: 79.8505 }, radiusM: 900, intensity: 1, reportCount: 14,
    incidentCategories: ['VERBAL_SEXUAL_HARASSMENT', 'UNWANTED_FOLLOWING'], safetyConcerns: ['UNSAFE_BUS_STOP'] },
  { ...western, id: 'western/hotspot-2', centre: { lat: 6.8935, lng: 79.8765 }, radiusM: 600, intensity: 0.55, reportCount: 7,
    incidentCategories: ['UNWANTED_PHYSICAL_CONTACT'], safetyConcerns: [] },
  { ...central, id: 'central/hotspot-1', centre: { lat: 7.2905, lng: 80.6335 }, radiusM: 700, intensity: 0.45, reportCount: 6,
    incidentCategories: ['UNWANTED_FOLLOWING'], safetyConcerns: ['ISOLATED_OR_DESERTED_ROAD'] },
  { ...southern, id: 'southern/hotspot-1', centre: { lat: 6.0325, lng: 80.2175 }, radiusM: 500, intensity: 0.3, reportCount: 4,
    incidentCategories: [], safetyConcerns: ['POOR_STREET_LIGHTING'] },
  { country: 'lk', region: 'northern', id: 'northern/hotspot-1', centre: { lat: 9.6645, lng: 80.0165 }, radiusM: 500, intensity: 0.2,
    reportCount: 3, incidentCategories: [], safetyConcerns: [] },
]

// District-level totals come from district-only reports. They are listed, never plotted.
export const sampleDistrictTotals: DistrictTotal[] = [
  { districtId: 'gampaha', region: 'western', reportCount: 9 },
  { districtId: 'galle', region: 'southern', reportCount: 4 },
  { districtId: 'kurunegala', region: 'north-western', reportCount: null },
  { districtId: 'batticaloa', region: 'eastern', reportCount: 5 },
]
