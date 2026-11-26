import { ApiError } from '../api/ApiError';
import type { AppServices, HotspotsRequest, HotspotsResult, JourneyService, JourneySession } from '../contracts';
import { sampleTranscript } from './fixtures/analysis';
import { searchDemoPlaces } from './fixtures/places';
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
  async share() {
    throw new ApiError('not-implemented', 'Sharing a journey needs the backend (API data mode).');
  },
  async stopSharing() { /* nothing was shared */ },
};

// Simulated latency makes loading and processing states visible in demos. Tests skip it.
const mockLatencyMs = process.env.NODE_ENV === 'test' ? 0 : 1200;
const wait = (ms: number) => new Promise<void>((resolve) => { setTimeout(resolve, ms); });

export const mockDataServices: Omit<AppServices, 'auth' | 'contacts'> = {
  reports: {
    async submitReport(submission) {
      await wait(mockLatencyMs);
      return {
        reportId: `mock-${Date.now().toString(36)}`,
        submittedAt: new Date().toISOString(),
        originalText: submission.description.trim(),
      };
    },
    async transcribeVoice() {
      await wait(mockLatencyMs);
      return { text: sampleTranscript };
    },
  },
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
    async getRouteAdvice(caseId) {
      // Route Risk runs on the backend only; the app shows the tool reasoning instead.
      return { caseId, status: 'unavailable', advice: null, source: null, language: 'en', evidenceQuality: null };
    },
  },
  journeys: mockJourneys,
};
