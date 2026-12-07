import type { AuthService, ContactService } from './account';
import type { ReportService } from './incident';
import type { JourneyService } from './journeys';
import type { PlacesService } from './places';
import type { SafetyMapService } from './safetyMap';
import type { StatusService } from './status';

export type {
  AuthService,
  ContactInput,
  ContactRelationship,
  ContactRequestContext,
  ContactService,
  EmergencyContact,
  LogInInput,
  RegistrationInput,
  User,
  VerifyEmailInput,
} from './account';
export type {
  ApproximateLocation,
  ConfidenceLevel,
  IncidentAnalysis,
  IncidentCategory,
  IncidentTime,
  LightingLevel,
  ReportReceipt,
  ReportRequestContext,
  ReportService,
  ReportSubmission,
  ReportingServiceResult,
  SeverityLevel,
  VoiceTranscript,
  VoiceTranscriptionRequest,
} from './incident';
export {
  consentChangeRequestSchema,
  consentChangeResponseSchema,
  consentDecisionSchema,
  consentNoticeLocaleSchema,
  consentNoticeLocalesSchema,
  countryConsentNoticesSchema,
  coarseLocationSchema,
  createReportRequestSchema,
  districtLocationSchema,
  getReportResponseSchema,
  locationKindSchema,
  prepareLocationSchema,
  prepareReportRequestSchema,
  preparationResponseSchema,
  preparedTextSchema,
  reportErrorEnvelopeSchema,
  reportErrorSchema,
  reportInputMethodSchema,
  reportLanguageSchema,
  reportLanguageSourceSchema,
  reportReceiptSchema,
  reportSubjectSchema,
  reportTimePeriods,
  reportTimeSchema,
  storedLocationSchema,
  tapDetailsRequestSchema,
  tapDetailsResponseSchema,
  transientCoordinatesSchema,
} from './reporting';
export type {
  ConsentChangeRequest,
  ConsentChangeResponse,
  ConsentNoticeLocale,
  CreateReportRequest,
  PreparationResponse,
  PrepareReportRequest,
  ReportErrorEnvelope,
  ReportReceipt as ReportingReceipt,
  TapDetailsRequest,
  TapDetailsResponse,
} from './reporting';
export type { ServiceStatus, StatusService } from './status';
export type { PlaceSearchRequest, PlacesService, PlaceSuggestion } from './places';
export type {
  BoundingBox,
  Coordinate,
  EvidenceLevel,
  Hotspot,
  HotspotsRequest,
  HelpPoint,
  HotspotsResult,
  Route,
  RouteAdvice,
  RouteComparisonRequest,
  AdviceLanguage,
  JourneyConfig,
  RouteComparisonResult,
  RouteRole,
  SafetyMapService,
  TimeOfDay,
  TimePeriod,
  TimePeriodFilter,
  TravelMode,
  ExtraTime,
} from './safetyMap';
export { TIMES_OF_DAY } from './safetyMap';
export type {
  JourneyContext,
  JourneyService,
  JourneySession,
  ShareSession,
  StartJourneyRequest,
} from './journeys';

export interface AppServices {
  status: StatusService;
  safetyMap: SafetyMapService;
  places: PlacesService;
  journeys: JourneyService;
  reports: ReportService;
  auth: AuthService;
  contacts: ContactService;
}
