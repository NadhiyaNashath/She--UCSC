import {
  AlertTriangle, Backpack, Bus, CircleHelp, Eye, EyeOff, Footprints, Hand, History, Info, LightbulbOff, MapPin,
  MessageSquareWarning, OctagonAlert, Route, ShieldAlert, type LucideIcon,
} from 'lucide-react'

import type { HotspotArea } from '../../services/authority/types'

// Display metadata for the hotspot issue codes, mirroring the mobile app (frontend/src/features/safety/constants/
// issueTypes.ts): the same codes, groups and colours, with Lucide icons standing in for the mobile icon set. An
// unrecognised code degrades to a neutral label and colour rather than breaking or being dropped.
const conduct = 'var(--color-coral-deep)' // being followed, harassment, contact, threats
const behaviour = 'var(--color-navy)' // staring and other conduct
const concern = 'var(--color-mint-deep)' // lighting, isolated roads, bus stops
const unknown = 'var(--color-issue-unknown)' // unclear or unrecognised

interface Meta { icon: LucideIcon; color: string }

const incidents: Record<string, Meta> = {
  UNWANTED_FOLLOWING: { icon: Footprints, color: conduct },
  VERBAL_SEXUAL_HARASSMENT: { icon: MessageSquareWarning, color: conduct },
  UNWANTED_PHYSICAL_CONTACT: { icon: Hand, color: conduct },
  THREATENING_BEHAVIOUR: { icon: AlertTriangle, color: conduct },
  UNCOMFORTABLE_STARING: { icon: Eye, color: behaviour },
  OTHER: { icon: MapPin, color: behaviour },
  UNCLEAR: { icon: CircleHelp, color: unknown },
  // The types Incident Analysis stores (report_analyses.incident_type), which the hotspots module now reports.
  verbal_harassment: { icon: MessageSquareWarning, color: conduct },
  physical_harassment: { icon: Hand, color: conduct },
  stalking: { icon: Footprints, color: conduct },
  indecent_exposure: { icon: EyeOff, color: conduct },
  sexual_assault: { icon: OctagonAlert, color: conduct },
  assault: { icon: OctagonAlert, color: conduct },
  threat: { icon: AlertTriangle, color: conduct },
  theft: { icon: Backpack, color: behaviour },
  unsafe_environment: { icon: LightbulbOff, color: concern },
  other: { icon: MapPin, color: behaviour },
}

const concerns: Record<string, Meta> = {
  POOR_STREET_LIGHTING: { icon: LightbulbOff, color: concern },
  ISOLATED_OR_DESERTED_ROAD: { icon: Route, color: concern },
  UNSAFE_BUS_STOP: { icon: Bus, color: concern },
  FEELING_UNSAFE_WITHOUT_CONFIRMED_INCIDENT: { icon: ShieldAlert, color: unknown },
  PREVIOUS_SAFETY_CONCERNS_AT_LOCATION: { icon: History, color: unknown },
  OTHER: { icon: Info, color: unknown },
  UNCLEAR: { icon: CircleHelp, color: unknown },
}

export interface IssueDisplay extends Meta { key: string; labelKey: string }

function display(kind: 'incident' | 'concern', code: string, table: Record<string, Meta>): IssueDisplay {
  const known = table[code] !== undefined
  return {
    key: `${kind}:${code}`,
    ...(table[code] ?? { icon: MapPin, color: unknown }),
    labelKey: known ? `issues.${kind}.${code}` : `issues.${kind}.UNKNOWN`,
  }
}

// Reported incidents before contextual concerns, so the more serious signal is read first (as in the mobile app).
// One chip per label: two codes that read the same (or two unrecognised ones) are never shown twice.
export const areaIssues = (area: HotspotArea): IssueDisplay[] => {
  const all = [
    ...area.incidentCategories.map((code) => display('incident', code, incidents)),
    ...area.safetyConcerns.map((code) => display('concern', code, concerns)),
  ]
  return all.filter((item, index) => all.findIndex((other) => other.labelKey === item.labelKey) === index)
}

export const areaMarkerColor = (area: HotspotArea) => areaIssues(area)[0]?.color ?? unknown

// Intensity drives the fill opacity only, with the mobile app's formula (alpha 40 to 110 of 255).
export const areaFillOpacity = (intensity: number) => (40 + Math.min(1, Math.max(0, intensity)) * 70) / 255
