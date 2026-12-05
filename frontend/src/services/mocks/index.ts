import { ApiError } from '../api/ApiError';
import type {
  AppServices,
  HotspotsRequest,
  HotspotsResult,
  JourneyService,
  JourneySession,
  ReportService,
  ReportingServiceResult,
} from '../contracts';
import type {
  ConsentNoticeLocale,
  CreateReportRequest,
  FollowupState,
  ReportReceipt as ReportingReceipt,
} from '../contracts/reporting';
import { reportTimeSchema } from '../contracts/reporting';
import { sampleTranscript } from './fixtures/analysis';
import { searchDemoPlaces } from './fixtures/places';
import { mapsConfig } from '../../config/maps';
import { demoHotspots } from './fixtures/safetyMap';
import { demoStatus } from './fixtures/status';
import { buildSyntheticComparison } from './fixtures/syntheticRoutes';

function withinBounds({ bounds }: HotspotsRequest, hotspot: HotspotsResult['hotspots'][number]) {
  if (!bounds) return true;
  const { southWest, northEast } = bounds;
  return (
    hotspot.center.latitude >= southWest.latitude &&
    hotspot.center.latitude <= northEast.latitude &&
    hotspot.center.longitude >= southWest.longitude &&
    hotspot.center.longitude <= northEast.longitude
  );
}

function matchesTimePeriod(
  hotspot: HotspotsResult['hotspots'][number],
  timePeriod: HotspotsRequest['timePeriod'],
) {
  return timePeriod === 'all' || hotspot.peakTimePeriod === null || hotspot.peakTimePeriod === timePeriod;
}

// Local only: lets the moving dot work offline. Nothing leaves the device, so
// sharing needs the backend and says so rather than faking a link.
const mockJourneyStore = new Map<string, JourneySession>();
const mockJourneys: JourneyService = {
  async start() {
    const now = new Date();
    const session: JourneySession = {
      id: `mock-journey-${now.getTime().toString(36)}`, status: 'active', startedAt: now.toISOString(),
      expiresAt: new Date(now.getTime() + 6 * 3_600_000).toISOString(), sharing: false, shareExpiresAt: null,
    };
    mockJourneyStore.set(session.id, session);
    return session;
  },
  async updateLocation(journeyId) {
    const session = mockJourneyStore.get(journeyId);
    if (!session) throw new ApiError('not-found', 'Journey not found.', 404);
    return session;
  },
  async stop(journeyId) {
    const session = mockJourneyStore.get(journeyId);
    if (!session) throw new ApiError('not-found', 'Journey not found.', 404);
    const stopped = { ...session, status: 'stopped' as const, sharing: false, shareExpiresAt: null };
    mockJourneyStore.delete(journeyId);
    return stopped;
  },
  async confirmArrival(journeyId) {
    const session = mockJourneyStore.get(journeyId);
    if (!session) throw new ApiError('not-found', 'Journey not found.', 404);
    return session;
  },
  async share() {
    throw new ApiError('not-implemented', 'Sharing a journey needs the backend (API data mode).');
  },
  async stopSharing() { /* nothing was shared */ },
};

// Simulated latency makes loading and processing states visible in demos. Tests skip it.
const mockLatencyMs = process.env.NODE_ENV === 'test' ? 0 : 1200;
const wait = (ms: number) => new Promise<void>((resolve) => { setTimeout(resolve, ms); });
const DEMO_LABEL = 'DEMO ONLY: this synthetic result was not sent or saved.';
const DEMO_TEXT = 'DEMO ONLY: no report was sent or saved.';
const DEMO_REPORT_ID = '00000000-0000-4000-8000-000000000101';
const DEMO_PREPARATION_ID = '00000000-0000-4000-8000-000000000102';
const DEMO_OPERATION_ID = '00000000-0000-4000-8000-000000000103';
const DEMO_TRANSCRIPTION_ID = '00000000-0000-4000-8000-000000000104';

function demoResult<T>(data: T): ReportingServiceResult<T> {
  return { mode: 'demo', label: DEMO_LABEL, data };
}

function demoReceipt(request?: CreateReportRequest, status: 'received' | 'withdrawn' = 'received'): ReportingReceipt {
  const decidedAt = new Date().toISOString();
  return {
    report_id: DEMO_REPORT_ID,
    reference_code: 'DEMO-REPORT-001',
    status,
    received_at: decidedAt,
    source_revision: request?.source_revision ?? 1,
    input_method: 'text',
    subject: request?.subject ?? 'me',
    country: request?.country ?? 'lk',
    region: request?.region ?? 'lk',
    time: request?.time == null ? null : reportTimeSchema.parse(request.time),
    redacted_source_text: DEMO_TEXT,
    english_text: DEMO_TEXT,
    language: 'en',
    language_source: 'detected',
    translation_status: 'not_required',
    location_kind: null,
    location: null,
    consent: {
      choice: request?.identity_sharing ?? 'anonymous',
      consent_notice_version: request?.consent_notice_version ?? 'demo',
      notice_locale: request?.notice_locale ?? 'en',
      decided_at: decidedAt,
    },
  };
}

const demoNoticeText = 'DEMO ONLY: this is not a real consent notice.';
const demoNotice: ConsentNoticeLocale = {
  published: true,
  text_needs_native_review: true,
  title: demoNoticeText,
  intro: demoNoticeText,
  option_anonymous_label: 'DEMO ONLY',
  option_anonymous_text: demoNoticeText,
  option_share_label: 'DEMO ONLY',
  option_share_text: demoNoticeText,
  footer: demoNoticeText,
};

// Fictional demo questions, as the backend issues them after an analysis lists missing details.
const DEMO_QUESTION_SET_ID = '00000000-0000-4000-8000-000000000104';
function demoFollowups(reportId: string): FollowupState {
  return {
    report_id: reportId, state: 'ready', rounds_used: 0, round: 1, question_set_id: DEMO_QUESTION_SET_ID,
    questions: [
      {
        question_id: '00000000-0000-4000-8000-000000000105', language: 'en', answer_type: 'single_choice',
        skippable: true, prompt: 'Roughly what time of day did it happen?',
        options: [
          { option_id: 'o1', label: 'Morning' }, { option_id: 'o2', label: 'Afternoon' },
          { option_id: 'o3', label: 'Evening' }, { option_id: 'o4', label: 'Night' },
          { option_id: 'not_sure', label: 'Not sure' },
        ],
      },
      {
        question_id: '00000000-0000-4000-8000-000000000106', language: 'en', answer_type: 'single_choice',
        skippable: true, prompt: 'Was anyone else around?',
        options: [
          { option_id: 'o1', label: 'Yes, someone saw it' }, { option_id: 'o2', label: 'People were nearby' },
          { option_id: 'o3', label: 'No one else was there' }, { option_id: 'not_sure', label: 'Not sure' },
        ],
      },
    ],
  };
}

const demoReports: ReportService = {
  async submitReport() {
    await wait(mockLatencyMs);
    return {
      reportId: `demo-report-${Date.now().toString(36)}`,
      submittedAt: new Date().toISOString(),
      originalText: DEMO_TEXT,
    };
  },
  async transcribeVoice() {
    // The recording is ignored: no audio leaves the device in demo mode.
    await wait(mockLatencyMs);
    return demoResult({
      transcription_id: DEMO_TRANSCRIPTION_ID,
      transcript: sampleTranscript,
      segments: [{ start_seconds: 0, end_seconds: 6, avg_logprob: -0.2, no_speech_prob: 0.01, needs_review: false }],
    });
  },
  async prepareReport(request) {
    await wait(mockLatencyMs);
    const now = new Date();
    return demoResult({
      preparation_id: DEMO_PREPARATION_ID,
      draft_id: request.draft_id,
      source_revision: request.source_revision,
      country: request.country,
      region: request.region,
      status: 'ready',
      created_at: now.toISOString(),
      expires_at: new Date(now.getTime() + 30 * 60_000).toISOString(),
      redacted_source_text: DEMO_TEXT,
      english_text: DEMO_TEXT,
      language: 'en',
      language_source: 'detected',
      translation_status: 'not_required',
      location_kind: null,
      location: null,
    });
  },
  async createReport(request) {
    await wait(mockLatencyMs);
    return demoResult(demoReceipt(request));
  },
  async getReport() {
    await wait(mockLatencyMs);
    return demoResult(demoReceipt());
  },
  async listReports() {
    await wait(mockLatencyMs);
    const receipt = demoReceipt();
    return demoResult({ items: [{ report_id: receipt.report_id, reference_code: receipt.reference_code,
      country: receipt.country, region: receipt.region, received_at: receipt.received_at,
      status: receipt.status, redacted_source_text: receipt.redacted_source_text,
      severity: 'medium' as const,
      analysis_state: 'completed' as const, integrity_state: 'completed' as const,
      integrity_status: null }], next_cursor: null });
  },
  async withdrawReport() {
    await wait(mockLatencyMs);
    return demoResult(demoReceipt(undefined, 'withdrawn'));
  },
  async deleteReport() {
    await wait(mockLatencyMs);
    return demoResult(undefined);
  },
  async updateConsent() {
    await wait(mockLatencyMs);
    return demoResult({ consent_id: DEMO_OPERATION_ID, replayed: false });
  },
  async addTapDetails() {
    await wait(mockLatencyMs);
    return demoResult({ addition_id: DEMO_OPERATION_ID, created: true, kind: 'tap_details' });
  },
  async getReportFollowups(reportId) {
    await wait(mockLatencyMs);
    return demoResult(demoFollowups(reportId));
  },
  async answerReportFollowups(_reportId, request) {
    await wait(mockLatencyMs);
    return demoResult({
      addition_id: DEMO_OPERATION_ID, created: true,
      kind: request.skip_round ? 'followup_skipped' as const : 'followup_answers' as const,
    });
  },
  async getConsentNotice() {
    await wait(mockLatencyMs);
    return demoResult({ ...demoNotice });
  },
};

export const mockDataServices: Omit<AppServices, 'auth' | 'contacts'> = {
  reports: demoReports,
  status: { async getStatus() { return { ...demoStatus }; } },
  places: {
    async searchPlaces({ query, limit = 6 }) {
      return searchDemoPlaces(query, limit);
    },
  },
  safetyMap: {
    async getJourneyConfig() {
      // The same values the Sri Lanka country record holds.
      return { country: 'lk', initialRegion: { ...mapsConfig.initialRegion }, travelModes: ['walk', 'drive'],
        languages: ['si', 'ta', 'en'] };
    },
    async getHotspots(request) {
      // Mirrors the server filters so the map behaves the same in both modes.
      const hotspots = demoHotspots.hotspots.filter(
        (hotspot) => withinBounds(request, hotspot) && matchesTimePeriod(hotspot, request.timePeriod),
      );
      return {
        ...demoHotspots,
        windowDays: request.windowDays ?? demoHotspots.windowDays,
        hotspots,
        evidenceLevel: hotspots.length === 0 ? 'insufficient' : demoHotspots.evidenceLevel,
      };
    },
    async compareRoutes(request) {
      const hotspots = demoHotspots.hotspots.filter((hotspot) =>
        matchesTimePeriod(hotspot, request.timePeriod),
      );
      return buildSyntheticComparison(
        request.origin,
        request.destination,
        hotspots,
        hotspots.length === 0 ? 'insufficient' : demoHotspots.evidenceLevel,
        request.travelMode,
      );
    },
    async getRouteAdvice(caseId) {
      // Route Risk runs on the backend only; the app shows the tool reasoning instead.
      return {
        caseId, status: 'unavailable', advice: null, source: null, language: 'en', evidenceQuality: null,
        recommendedRouteId: null, pickedBy: null, fallbackReason: null,
      };
    },
  },
  journeys: mockJourneys,
};
