import { useCallback, useEffect, useRef, useState } from 'react';
import { Vibration } from 'react-native';

import type { Coordinate, Hotspot, TravelMode } from '../../../services/contracts';
import {
  LOOKAHEAD_M,
  MAX_WARNING_ACCURACY_M,
  OFF_ROUTE_M,
  aheadByHeading,
  aheadOnRoute,
  areasContaining,
  closestOnRoute,
  headingFrom,
  stepWarnings,
  type Approach,
  type WarningPhase,
} from '../utils/approach';

// Two short pulses as an area comes up; one longer one on entering it. The
// arrival buzz is a plain single one, so the three can be told apart.
export const APPROACH_BUZZ = [0, 250, 150, 250];
export const ENTER_BUZZ = [0, 500];
// Enough recent fixes to read a direction from.
const FIXES_KEPT = 8;

interface ApproachInput {
  active: boolean;
  position: Coordinate | null;
  accuracyMeters: number | null;
  // The line being followed; null to go by the direction of travel.
  routePoints: readonly Coordinate[] | null;
  areas: readonly Hotspot[];
  travelMode: TravelMode;
}

/**
 * Says which reported areas are coming up, before she is in one. Each area is
 * announced once, with a buzz, and once more on entering; "OK" hides an
 * announcement until the area is behind her.
 */
export function useApproachWarnings({ active, position, accuracyMeters, routePoints, areas, travelMode }: ApproachInput) {
  const [ahead, setAhead] = useState<Approach[]>([]);
  const phases = useRef<Map<string, WarningPhase>>(new Map());
  const fixes = useRef<Coordinate[]>([]);
  const dismissed = useRef<Set<string>>(new Set());
  // Read when a fix arrives, so only a new fix (not a new list) re-runs the check.
  const inputs = useRef({ routePoints, areas, travelMode });
  useEffect(() => { inputs.current = { routePoints, areas, travelMode }; }, [areas, routePoints, travelMode]);

  // A journey that ends takes its warnings with it.
  const [wasActive, setWasActive] = useState(active);
  if (wasActive !== active) {
    setWasActive(active);
    if (!active) setAhead([]);
  }
  useEffect(() => {
    if (active) return;
    phases.current = new Map();
    fixes.current = [];
    dismissed.current = new Set();
  }, [active]);

  useEffect(() => {
    if (!active || !position) return;
    if (accuracyMeters !== null && accuracyMeters > MAX_WARNING_ACCURACY_M) return;
    const last = fixes.current.at(-1);
    if (!last || last.latitude !== position.latitude || last.longitude !== position.longitude) {
      fixes.current = [...fixes.current.slice(1 - FIXES_KEPT), position];
    }
    const { routePoints: line, areas: known, travelMode: mode } = inputs.current;
    const lookahead = LOOKAHEAD_M[mode];
    const spot = line ? closestOnRoute(line, position) : null;
    const found = line && spot && spot.awayM <= OFF_ROUTE_M
      ? aheadOnRoute(line, position, known, lookahead)
      : aheadByHeading(position, headingFrom(fixes.current), known, lookahead);
    const step = stepWarnings(phases.current, found, areasContaining(position, known), position, known, lookahead);
    phases.current = step.phases;
    for (const id of dismissed.current) if (!step.phases.has(id)) dismissed.current.delete(id);
    if (step.newlyInside.length > 0) Vibration.vibrate(ENTER_BUZZ);
    else if (step.newlyAhead.length > 0) Vibration.vibrate(APPROACH_BUZZ);
    setAhead(found.filter(({ area }) => step.phases.get(area.id) === 'approaching' && !dismissed.current.has(area.id)));
  }, [accuracyMeters, active, position]);

  const dismiss = useCallback((areaId: string) => {
    dismissed.current.add(areaId);
    setAhead((current) => current.filter(({ area }) => area.id !== areaId));
  }, []);

  return { ahead, dismiss };
}
