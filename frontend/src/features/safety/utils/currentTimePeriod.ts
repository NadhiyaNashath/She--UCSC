import type { TimePeriod } from '../../../services/contracts';

// The report screen's categories (see the safety and reporting locale files).
// Hours: late night 00-05, morning 05-12, afternoon 12-17, evening 17-21,
// night 21-24. The backend uses the same hours where it reads a clock time.
export function currentTimePeriod(now: Date = new Date()): TimePeriod {
  const hour = now.getHours();
  if (hour < 5) return 'late_night';
  if (hour < 12) return 'morning';
  if (hour < 17) return 'afternoon';
  if (hour < 21) return 'evening';
  return 'night';
}
