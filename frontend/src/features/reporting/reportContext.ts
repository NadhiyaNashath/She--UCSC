import type { DraftTimePeriod, ReportingDraft } from './reportDraftState';

export function contextPeriod(clock: string): Exclude<DraftTimePeriod, 'unknown'> {
  const hour = Number(clock.slice(0, 2));
  if (hour < 5) return 'late_night';
  if (hour < 12) return 'morning';
  if (hour < 17) return 'afternoon';
  if (hour < 21) return 'evening';
  return 'night';
}

export function reportContext(draft: ReportingDraft) {
  const context = draft.preparedResult?.integrityContext;
  const clock = context?.clock_time ?? draft.clockTime;
  const period = clock ? contextPeriod(clock)
    : context?.period ?? draft.followUpPeriod ?? (draft.timePeriod !== 'unknown' ? draft.timePeriod : undefined);
  const lightingRequired = clock ? clock >= '18:00' || clock < '06:00'
    : period === 'evening' || period === 'night' || period === 'late_night';
  const lighting = lightingRequired ? context?.street_lighting ?? draft.streetLighting : undefined;
  return {
    clock, period, lightingRequired, lighting,
    askTime: !context?.period && !clock && draft.timePeriod === 'unknown',
    askLighting: lightingRequired && !context?.street_lighting,
    complete: Boolean(period && (!lightingRequired || lighting)),
  };
}
