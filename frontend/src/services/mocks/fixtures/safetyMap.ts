import { hotspotsResultSchema } from '../../contracts/safetyMap';

// SYNTHETIC DEMO DATA. These areas are invented for interface development and
// do not represent real reports, real incidents, or real risk at any of these
// places. Shaped like the backend's coarsened (~1 km grid) hotspots.

const demoHotspotsWire = {
  generated_at: '2026-11-26T08:00:00Z',
  country: 'lk',
  window_days: 30,
  min_reports_per_hotspot: 3,
  grid_version: 'spherical-bands-v1',
  suppressed_area_count: 4,
  evidence_level: 'limited',
  data_source: 'synthetic',
  hotspots: [
    {
      id: 'demo-hotspot-1',
      center: { lat: 6.8905, lng: 79.8565 },
      area_name: 'Bambalapitiya, Colombo',
      radius_m: 520,
      report_count: 9,
      intensity: 0.82,
      top_incident_categories: ['UNWANTED_FOLLOWING', 'VERBAL_SEXUAL_HARASSMENT'],
      top_safety_concerns: [],
      peak_time_period: 'evening',
      most_recent_report_days_ago: 2,
      mean_confidence: 0.88,
      evidence_level: 'moderate',
    },
    {
      id: 'demo-hotspot-2',
      center: { lat: 6.9355, lng: 79.85 },
      area_name: 'Fort, Colombo',
      radius_m: 600,
      report_count: 12,
      intensity: 0.64,
      top_incident_categories: ['UNWANTED_PHYSICAL_CONTACT', 'VERBAL_SEXUAL_HARASSMENT'],
      top_safety_concerns: ['UNSAFE_BUS_STOP'],
      peak_time_period: 'afternoon',
      most_recent_report_days_ago: 5,
      mean_confidence: 0.79,
      evidence_level: 'moderate',
    },
    {
      id: 'demo-hotspot-3',
      center: { lat: 6.8649, lng: 79.8997 },
      area_name: 'Nugegoda',
      radius_m: 500,
      report_count: 5,
      intensity: 0.41,
      top_incident_categories: ['UNCOMFORTABLE_STARING'],
      top_safety_concerns: ['POOR_STREET_LIGHTING'],
      peak_time_period: 'night',
      most_recent_report_days_ago: 11,
      mean_confidence: 0.54,
      evidence_level: 'limited',
    },
    {
      id: 'demo-hotspot-4',
      center: { lat: 6.0329, lng: 80.2168 },
      area_name: null,
      radius_m: 700,
      report_count: 3,
      intensity: 0.18,
      top_incident_categories: [],
      top_safety_concerns: [],
      peak_time_period: null,
      most_recent_report_days_ago: 24,
      // No analysis yet: confidence is unknown, not low.
      mean_confidence: null,
      evidence_level: 'limited',
    },
  ],
} as const;

// Parsed at module load so a fixture can never drift from the contract.
export const demoHotspots = hotspotsResultSchema.parse(demoHotspotsWire);
