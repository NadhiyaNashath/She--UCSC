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
} from './account';
export type {
  ApproximateLocation,
  ConfidenceLevel,
  IncidentAnalysis,
  IncidentCategory,
  IncidentTime,
  LightingLevel,
  ReportReceipt,
  ReportService,
  ReportSubmission,
  SeverityLevel,
  VoiceTranscript,
} from './incident';
export type { ServiceStatus, StatusService } from './status';
export type { PlaceSearchRequest, PlacesService, PlaceSuggestion } from './places';
export type {
  BoundingBox,
  Coordinate,
  EvidenceLevel,
  Hotspot,
  HotspotsRequest,
  HotspotsResult,
  Route,
  RouteAdvice,
  RouteComparisonRequest,
  AdviceLanguage,
  RouteComparisonResult,
  RouteRole,
  SafetyMapService,
  TimePeriod,
  TimePeriodFilter,
  TravelMode,
} from './safetyMap';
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
