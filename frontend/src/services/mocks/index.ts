import type {
  AppServices,
  HotspotsRequest,
  HotspotsResult,
  ReportService,
  ReportingServiceResult,
} from '../contracts';
import type {
  ConsentNoticeLocale,
  CreateReportRequest,
  ReportReceipt as ReportingReceipt,
} from '../contracts/reporting';
import { reportTimeSchema } from '../contracts/reporting';
import { sampleTranscript } from './fixtures/analysis';
import { searchDemoPlaces } from './fixtures/places';
import { demoHotspots } from './fixtures/safetyMap';
import { demoStatus } from './fixtures/status';
import { buildSyntheticComparison } from './fixtures/syntheticRoutes';

function withinBounds({ bounds }: HotspotsRequest, hotspot: HotspotsResult['hotspots'][number]) {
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

// Simulated latency makes loading and processing states visible in demos. Tests skip it.
const mockLatencyMs = process.env.NODE_ENV === 'test' ? 0 : 1200;
const wait = (ms: number) => new Promise<void>((resolve) => { setTimeout(resolve, ms); });
const DEMO_LABEL = 'DEMO ONLY: this synthetic result was not sent or saved.';
const DEMO_TEXT = 'DEMO ONLY: no report was sent or saved.';
const DEMO_REPORT_ID = '00000000-0000-4000-8000-000000000101';
const DEMO_PREPARATION_ID = '00000000-0000-4000-8000-000000000102';
const DEMO_OPERATION_ID = '00000000-0000-4000-8000-000000000103';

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
    await wait(mockLatencyMs);
    return { text: `${DEMO_TEXT} ${sampleTranscript}` };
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
  },
};
