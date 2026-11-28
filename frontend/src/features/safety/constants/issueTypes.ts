import type { Hotspot, Route } from '../../../services/contracts';
import { tokens } from '../../../shared/theme/tokens';

// Display metadata for the incident-AI vocabularies
// (`incident_ai_analyses.IncidentCategory` and `SafetyConcernCategory`).
// OTHER and UNCLEAR exist in both enums, so the two are kept apart. An
// unrecognised code must degrade to a neutral label rather than break or be
// dropped silently.

export interface IssueDisplay {
  key: string;
  icon: string;
  color: string;
  labelKey: string;
}

type DisplayMeta = Omit<IssueDisplay, 'key' | 'labelKey'>;

const incidentCategories: Record<string, DisplayMeta> = {
  UNWANTED_FOLLOWING: { icon: 'shoe-print', color: tokens.colors.map.issueConduct },
  VERBAL_SEXUAL_HARASSMENT: { icon: 'comment-alert-outline', color: tokens.colors.map.issueConduct },
  UNWANTED_PHYSICAL_CONTACT: { icon: 'hand-back-right-outline', color: tokens.colors.map.issueConduct },
  THREATENING_BEHAVIOUR: { icon: 'alert-outline', color: tokens.colors.map.issueConduct },
  UNCOMFORTABLE_STARING: { icon: 'eye-outline', color: tokens.colors.map.issueBehaviour },
  OTHER: { icon: 'map-marker-alert-outline', color: tokens.colors.map.issueBehaviour },
  UNCLEAR: { icon: 'help-circle-outline', color: tokens.colors.map.issueUnknown },
  // The types Incident Analysis stores (report_analyses.incident_type).
  verbal_harassment: { icon: 'comment-alert-outline', color: tokens.colors.map.issueConduct },
  physical_harassment: { icon: 'hand-back-right-outline', color: tokens.colors.map.issueConduct },
  stalking: { icon: 'shoe-print', color: tokens.colors.map.issueConduct },
  indecent_exposure: { icon: 'eye-off-outline', color: tokens.colors.map.issueConduct },
  sexual_assault: { icon: 'alert-octagon-outline', color: tokens.colors.map.issueConduct },
  assault: { icon: 'alert-octagon-outline', color: tokens.colors.map.issueConduct },
  threat: { icon: 'alert-outline', color: tokens.colors.map.issueConduct },
  theft: { icon: 'bag-personal-off-outline', color: tokens.colors.map.issueBehaviour },
  unsafe_environment: { icon: 'lightbulb-off-outline', color: tokens.colors.map.issueConcern },
  other: { icon: 'map-marker-alert-outline', color: tokens.colors.map.issueBehaviour },
};

const safetyConcerns: Record<string, DisplayMeta> = {
  POOR_STREET_LIGHTING: { icon: 'lightbulb-off-outline', color: tokens.colors.map.issueConcern },
  ISOLATED_OR_DESERTED_ROAD: { icon: 'road-variant', color: tokens.colors.map.issueConcern },
  UNSAFE_BUS_STOP: { icon: 'bus-stop', color: tokens.colors.map.issueConcern },
  FEELING_UNSAFE_WITHOUT_CONFIRMED_INCIDENT: {
    icon: 'account-alert-outline',
    color: tokens.colors.map.issueUnknown,
  },
  PREVIOUS_SAFETY_CONCERNS_AT_LOCATION: {
    icon: 'history',
    color: tokens.colors.map.issueUnknown,
  },
  OTHER: { icon: 'information-outline', color: tokens.colors.map.issueUnknown },
  UNCLEAR: { icon: 'help-circle-outline', color: tokens.colors.map.issueUnknown },
};

const unknownMeta: DisplayMeta = {
  icon: 'map-marker-alert-outline',
  color: tokens.colors.map.issueUnknown,
};

function toDisplay(
  kind: 'incident' | 'concern',
  code: string,
  table: Record<string, DisplayMeta>,
): IssueDisplay {
  const known = table[code] !== undefined;
  return {
    key: `${kind}:${code}`,
    ...(table[code] ?? unknownMeta),
    labelKey: known ? `issues.${kind}.${code}` : `issues.${kind}.UNKNOWN`,
  };
}

export function incidentCategoryDisplay(code: string) {
  return toDisplay('incident', code, incidentCategories);
}

export function safetyConcernDisplay(code: string) {
  return toDisplay('concern', code, safetyConcerns);
}

// Reported incidents are listed before contextual concerns so the more serious
// signal is read first.
export function hotspotIssues(hotspot: Hotspot): IssueDisplay[] {
  return [
    ...hotspot.topIncidentCategories.map(incidentCategoryDisplay),
    ...hotspot.topSafetyConcerns.map(safetyConcernDisplay),
  ];
}

export function routeIssues(route: Route): IssueDisplay[] {
  return [
    ...route.incidentCategories.map(incidentCategoryDisplay),
    ...route.safetyConcerns.map(safetyConcernDisplay),
  ];
}

// Intensity drives opacity only. Colour alone never carries meaning, so every
// area is also labelled with its issue types and report count.
export function hotspotFill(intensity: number) {
  const alpha = Math.round(40 + Math.min(1, Math.max(0, intensity)) * 70)
    .toString(16)
    .padStart(2, '0');
  return `${tokens.colors.map.area}${alpha}`;
}

export function hotspotMarkerColor(hotspot: Hotspot) {
  return hotspotIssues(hotspot)[0]?.color ?? tokens.colors.map.issueUnknown;
}
