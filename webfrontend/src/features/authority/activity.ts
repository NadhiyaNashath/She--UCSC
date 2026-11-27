// Bands describe the amount of reported activity, never danger. Every shown cell already has at least three.
export const activityBands = [
  { key: 'fewer', min: 3, swatch: 'bg-activity-low', color: 'var(--color-activity-low)' },
  { key: 'more', min: 6, swatch: 'bg-activity-moderate', color: 'var(--color-activity-moderate)' },
  { key: 'most', min: 10, swatch: 'bg-activity-high', color: 'var(--color-activity-high)' },
] as const

export type ActivityBand = (typeof activityBands)[number]

export const bandFor = (count: number): ActivityBand =>
  [...activityBands].reverse().find((band) => count >= band.min) ?? activityBands[0]
