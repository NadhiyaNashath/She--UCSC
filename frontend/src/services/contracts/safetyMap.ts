import { z } from 'zod';

// Safety map and journey planner contract (owner A). Mirrors the backend
// schemas in project/app/modules/{hotspots,journeys}/schemas.py. The backend
// emits snake_case and {lat, lng}; these schemas validate the wire shape and
// expose camelCase { latitude, longitude } models to the app.

export const coordinateSchema = z.object({
  latitude: z.number().min(-90).max(90),
  longitude: z.number().min(-180).max(180),
});

export type Coordinate = z.infer<typeof coordinateSchema>;

// The backend's shared Coordinates shape. Converted once, here.
export const wireCoordinateSchema = z
  .object({ lat: z.number().min(-90).max(90), lng: z.number().min(-180).max(180) })
  .transform(({ lat, lng }): Coordinate => ({ latitude: lat, longitude: lng }));

export const toWireCoordinate = ({ latitude, longitude }: Coordinate) => ({ lat: latitude, lng: longitude });

// Same vocabulary as reports.time_period, so the filter and the stored value
// need no translation between modules.
export const timePeriodSchema = z.enum([
  'morning', 'afternoon', 'evening', 'night', 'late_night', 'unknown',
]);
export const timePeriodFilterSchema = z.enum([
  'all', 'morning', 'afternoon', 'evening', 'night', 'late_night', 'unknown',
]);

export type TimePeriod = z.infer<typeof timePeriodSchema>;
export type TimePeriodFilter = z.infer<typeof timePeriodFilterSchema>;

// Category vocabularies belong to Incident Analysis. Accept any string so an
// added category cannot break the map; unknown codes degrade to a neutral label.
export const incidentCategorySchema = z.string().min(1);
export const safetyConcernSchema = z.string().min(1);

// How well the reports support what is shown. Absence of reports is
// "insufficient", never safety.
export const evidenceLevelSchema = z.enum(['insufficient', 'limited', 'moderate']);

export type EvidenceLevel = z.infer<typeof evidenceLevelSchema>;

// Report locations are coarsened to a ~1 km grid before storage, so a published
// area is never tighter than half a cell.
export const MIN_HOTSPOT_RADIUS_M = 500;

const hotspotWireSchema = z.object({
  id: z.string().min(1),
  center: wireCoordinateSchema,
  area_name: z.string().nullable(),
  radius_m: z.number().min(MIN_HOTSPOT_RADIUS_M),
  report_count: z.number().int().min(3),
  intensity: z.number().min(0).max(1),
  top_incident_categories: z.array(incidentCategorySchema).max(3),
  top_safety_concerns: z.array(safetyConcernSchema).max(3),
  peak_time_period: timePeriodSchema.nullable(),
  most_recent_report_days_ago: z.number().int().min(0),
  // Null until Incident Analysis stores a confidence for these reports.
  mean_confidence: z.number().min(0).max(1).nullable(),
  evidence_level: evidenceLevelSchema,
});

export const hotspotSchema = hotspotWireSchema.transform((hotspot) => ({
  id: hotspot.id,
  center: hotspot.center,
  areaName: hotspot.area_name,
  radiusM: hotspot.radius_m,
  reportCount: hotspot.report_count,
  intensity: hotspot.intensity,
  topIncidentCategories: hotspot.top_incident_categories,
  topSafetyConcerns: hotspot.top_safety_concerns,
  peakTimePeriod: hotspot.peak_time_period,
  mostRecentReportDaysAgo: hotspot.most_recent_report_days_ago,
  meanConfidence: hotspot.mean_confidence,
  evidenceLevel: hotspot.evidence_level,
}));

export type Hotspot = z.infer<typeof hotspotSchema>;

export const hotspotsResultSchema = z
  .object({
    generated_at: z.string().min(1),
    country: z.string().min(2),
    window_days: z.number().int().positive(),
    min_reports_per_hotspot: z.number().int().min(3),
    grid_version: z.string().min(1),
    hotspots: z.array(hotspotSchema),
    // Places withheld for having too few reports, stated rather than left blank.
    suppressed_area_count: z.number().int().min(0),
    evidence_level: evidenceLevelSchema,
    // Fictional fixture data is labelled as such, never passed off as real.
    data_source: z.enum(['database', 'synthetic']),
  })
  .transform((result) => ({
    generatedAt: result.generated_at,
    windowDays: result.window_days,
    minReportsPerHotspot: result.min_reports_per_hotspot,
    hotspots: result.hotspots,
    suppressedAreaCount: result.suppressed_area_count,
    evidenceLevel: result.evidence_level,
    dataSource: result.data_source,
  }));

export type HotspotsResult = z.infer<typeof hotspotsResultSchema>;

export interface BoundingBox {
  southWest: Coordinate;
  northEast: Coordinate;
}

export interface HotspotsRequest {
  // Omitted: the whole country. Areas are clustered from every report in the
  // box, so a small box would make areas at its edge shrink or vanish.
  bounds?: BoundingBox;
  timePeriod: TimePeriodFilter;
  windowDays?: number;
}

// Matches the country record's enabled_travel_modes.
export const travelModeSchema = z.enum(['walk', 'drive']);
export const routeRoleSchema = z.enum(['fastest', 'lower-exposure', 'alternative', 'avoids-all']);

// How much longer the traveller accepts to pass fewer reported areas. What each
// choice means in minutes depends on the trip, and comes back with the routes.
export const extraTimeSchema = z.enum(['default', 'more', 'any']);

export type ExtraTime = z.infer<typeof extraTimeSchema>;
export type RouteRole = z.infer<typeof routeRoleSchema>;
export type TravelMode = z.infer<typeof travelModeSchema>;

// A police station near a route, from OpenStreetMap: somewhere to ask for help,
// not a sign that the route has fewer incidents. Unnamed ones have a null name.
const helpPointWireSchema = z.object({
  kind: z.literal('police'),
  name: z.string().min(1).max(80).nullable(),
  lat: z.number().min(-90).max(90),
  lng: z.number().min(-180).max(180),
  metres_from_route: z.number().int().min(0),
  km_from_start: z.number().min(0),
}).transform((point) => ({
  kind: point.kind,
  name: point.name,
  coordinate: { latitude: point.lat, longitude: point.lng },
  metresFromRoute: point.metres_from_route,
  kmFromStart: point.km_from_start,
}));

export type HelpPoint = z.infer<typeof helpPointWireSchema>;

// The times of day reports are counted for: the filter's choices without "all" and "unknown".
export const TIMES_OF_DAY = ['morning', 'afternoon', 'evening', 'night', 'late_night'] as const;
export type TimeOfDay = (typeof TIMES_OF_DAY)[number];
const timeOfDaySchema = z.enum(TIMES_OF_DAY);

const routeWireSchema = z.object({
  id: z.string().min(1),
  role: routeRoleSchema,
  time_minutes: z.number().min(0),
  distance_km: z.number().min(0),
  extra_minutes: z.number().min(0),
  // Reported areas the route enters: the number worth saying aloud.
  exposure_count: z.number().int().min(0),
  // Relative proximity to reported areas, 0-100. Not a safety score.
  exposure_score: z.number().min(0).max(100),
  // How far the route runs inside reported areas.
  area_distance_km: z.number().min(0).default(0),
  recommended: z.boolean(),
  reasoning: z.string(),
  geometry: z.array(wireCoordinateSchema).min(2),
  incident_categories: z.array(incidentCategorySchema).max(3),
  safety_concerns: z.array(safetyConcernSchema).max(3),
  // Absent from older backends: no stations listed.
  help_points: z.array(helpPointWireSchema).max(30).default([]),
  // Reports in the areas the route enters, per time of day. Only when every
  // route is exposed; a time with too few reports to form an area counts 0.
  reports_by_time: z.record(timeOfDaySchema, z.number().int().min(0)).nullable().default(null),
});

export const routeSchema = routeWireSchema.transform((route) => ({
  id: route.id,
  role: route.role,
  durationSeconds: Math.round(route.time_minutes * 60),
  distanceMeters: Math.round(route.distance_km * 1000),
  extraDurationSeconds: Math.round(route.extra_minutes * 60),
  geometry: route.geometry,
  exposureScore: route.exposure_score,
  areaDistanceMeters: Math.round(route.area_distance_km * 1000),
  hotspotsPassed: route.exposure_count,
  recommended: route.recommended,
  reasoning: route.reasoning,
  incidentCategories: route.incident_categories,
  safetyConcerns: route.safety_concerns,
  helpPoints: route.help_points,
  reportsByTime: route.reports_by_time as Partial<Record<TimeOfDay, number>> | null,
}));

export type Route = z.infer<typeof routeSchema>;

// Codes the app renders in the viewer's language. Unknown codes are ignored.
export const reasonCodeSchema = z.string().min(1);

export const routeComparisonResultSchema = z
  .object({
    country: z.string(),
    region: z.string(),
    mode: travelModeSchema,
    time_period: timePeriodFilterSchema,
    routes: z.array(routeSchema).min(1).max(4),
    // Null when no route lowers exposure enough for the detour: a valid answer.
    recommended_route_id: z.string().min(1).nullable(),
    // Always named, even when it does not clear the bar for a recommendation.
    lowest_exposure_route_id: z.string().min(1).nullable(),
    // Enters no avoidable reported area, offered however long it takes.
    clear_route_id: z.string().min(1).nullable(),
    origin_in_reported_area: z.boolean(),
    destination_in_reported_area: z.boolean(),
    evidence_level: evidenceLevelSchema,
    // False: the routing service was unreachable, the paths are approximate lines.
    uses_street_network: z.boolean(),
    // The routing service has only a car profile, so walking follows roads.
    pedestrian_profile_available: z.boolean(),
    hotspot_data_available: z.boolean(),
    reason_codes: z.array(reasonCodeSchema),
    reasoning: z.string(),
    advice: z.object({ case_id: z.string().min(1), status: z.enum(['pending', 'unavailable']) }),
    extra_time: extraTimeSchema.default('default'),
    extra_time_limits: z.object({ default: z.number().min(0), more: z.number().min(0) }).nullable().default(null),
    // A route passing fewer areas that needs more extra time than was chosen.
    hidden_route: z.object({ extra_minutes: z.number().min(1), extra_time: extraTimeSchema })
      .nullable().default(null),
    // Every route that may be suggested enters a reported area it could avoid,
    // and no route avoiding them is shown or needs more extra time.
    all_routes_exposed: z.boolean().default(false),
  })
  .transform((result) => ({
    routes: result.routes,
    recommendedRouteId: result.recommended_route_id,
    lowestExposureRouteId: result.lowest_exposure_route_id,
    clearRouteId: result.clear_route_id,
    originInReportedArea: result.origin_in_reported_area,
    destinationInReportedArea: result.destination_in_reported_area,
    evidenceLevel: result.evidence_level,
    travelMode: result.mode,
    usesStreetNetwork: result.uses_street_network,
    pedestrianProfileAvailable: result.pedestrian_profile_available,
    hotspotDataAvailable: result.hotspot_data_available,
    reasonCodes: result.reason_codes,
    reasoning: result.reasoning,
    advice: { caseId: result.advice.case_id, status: result.advice.status },
    extraTime: result.extra_time,
    extraTimeLimits: result.extra_time_limits,
    hiddenRoute: result.hidden_route
      ? { extraMinutes: result.hidden_route.extra_minutes, extraTime: result.hidden_route.extra_time }
      : null,
    allRoutesExposed: result.all_routes_exposed,
    // The time of day these routes were compared for.
    timePeriod: result.time_period,
  }));

export type RouteComparisonResult = z.infer<typeof routeComparisonResultSchema>;

export interface RouteComparisonRequest {
  origin: Coordinate;
  destination: Coordinate;
  timePeriod: TimePeriodFilter;
  travelMode: TravelMode;
  extraTime?: ExtraTime;
  language?: AdviceLanguage;
}

export type AdviceLanguage = 'en' | 'si' | 'ta';

// Route Risk advice, drafted in the background and audited by Integrity.
export const routeAdviceSchema = z
  .object({
    case_id: z.string().min(1),
    status: z.enum(['pending', 'ready', 'unavailable']),
    advice: z.string().nullable(),
    source: z.enum(['route_risk_agent', 'template']).nullable(),
    estimate: z.literal(true),
    // Why the text comes from the route data: null when no AI model is switched on.
    fallback_reason: z.enum(['single_route', 'nothing_reported', 'ai_unavailable', 'check_failed']).nullable().default(null),
    // In the language the routes were requested in.
    language: z.enum(['en', 'si', 'ta']).default('en'),
    // Integrity's assessment of the reported areas near the journey.
    evidence_quality: z.enum(['insufficient', 'limited', 'sufficient']).nullable().default(null),
    // The route recommended with this advice, and whether the AI or the rules chose it.
    recommended_route_id: z.string().nullable().default(null),
    picked_by: z.enum(['ai', 'rules']).nullable().default(null),
  })
  .transform((advice) => ({
    caseId: advice.case_id,
    status: advice.status,
    advice: advice.advice,
    source: advice.source,
    fallbackReason: advice.fallback_reason,
    language: advice.language,
    evidenceQuality: advice.evidence_quality,
    recommendedRouteId: advice.recommended_route_id,
    pickedBy: advice.picked_by,
  }));

export type RouteAdvice = z.infer<typeof routeAdviceSchema>;

// The planner's start-up settings, read from the country record on the backend
// (GET /journeys/config), so the same app shows any configured country.
export const journeyConfigSchema = z
  .object({
    country: z.string(),
    map_region: z.object({
      bounding_box: z.object({ south: z.number(), west: z.number(), north: z.number(), east: z.number() }),
      default_centre: z.object({ lat: z.number(), lng: z.number() }),
      default_zoom: z.number(),
    }),
    enabled_travel_modes: z.array(z.string()).min(1),
    enabled_languages: z.array(z.string()).min(1),
    default_language: z.string(),
  })
  .transform((config) => {
    const box = config.map_region.bounding_box;
    // Modes this app knows how to offer; anything newer is left out, not guessed.
    const travelModes = config.enabled_travel_modes.filter(
      (mode): mode is TravelMode => travelModeSchema.safeParse(mode).success);
    return {
      country: config.country,
      initialRegion: {
        latitude: config.map_region.default_centre.lat,
        longitude: config.map_region.default_centre.lng,
        latitudeDelta: Math.max(0.01, box.north - box.south),
        longitudeDelta: Math.max(0.01, box.east - box.west),
      },
      travelModes,
      languages: config.enabled_languages,
    };
  });

export type JourneyConfig = z.infer<typeof journeyConfigSchema>;

export interface SafetyMapService {
  getJourneyConfig(): Promise<JourneyConfig>;
  getHotspots(request: HotspotsRequest): Promise<HotspotsResult>;
  compareRoutes(request: RouteComparisonRequest): Promise<RouteComparisonResult>;
  getRouteAdvice(caseId: string): Promise<RouteAdvice>;
}
