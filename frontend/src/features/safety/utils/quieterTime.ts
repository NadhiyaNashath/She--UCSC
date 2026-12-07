import { TIMES_OF_DAY, type TimeOfDay, type TimePeriodFilter } from '../../../services/contracts';

// Fewer than this many reports apart is too small a difference to point to.
export const MIN_REPORT_GAP = 2;

export type QuieterTime =
  // She chose a time of day, and another has fewer reports on this route.
  | { kind: 'other'; period: TimeOfDay; count: number; chosenCount: number }
  // She chose any time: when the reports on this route are most and fewest.
  | { kind: 'spread'; period: TimeOfDay; count: number; busiest: TimeOfDay; busiestCount: number };

/**
 * A time of day with clearly fewer reports on this route, from the server's
 * counts, or null. Never a claim about risk: only the reports are compared, and
 * a time with too few reports to form an area counts 0, so the wording says
 * "fewer reports", never "safer".
 */
export function quieterTime(counts: Partial<Record<TimeOfDay, number>> | null,
  chosen: TimePeriodFilter): QuieterTime | null {
  if (!counts) return null;
  const known = TIMES_OF_DAY.filter((period) => counts[period] !== undefined);
  if (known.length < 2) return null;
  const count = (period: TimeOfDay) => counts[period] ?? 0;
  // Earlier in the day wins a tie: the list is in the order of the day.
  const fewest = known.reduce((best, period) => (count(period) < count(best) ? period : best));
  if ((TIMES_OF_DAY as readonly string[]).includes(chosen)) {
    const mine = chosen as TimeOfDay;
    const chosenCount = count(mine);
    if (fewest === mine || chosenCount - count(fewest) < MIN_REPORT_GAP) return null;
    return { kind: 'other', period: fewest, count: count(fewest), chosenCount };
  }
  const busiest = known.reduce((best, period) => (count(period) > count(best) ? period : best));
  if (count(busiest) - count(fewest) < MIN_REPORT_GAP) return null;
  return { kind: 'spread', period: fewest, count: count(fewest), busiest, busiestCount: count(busiest) };
}
