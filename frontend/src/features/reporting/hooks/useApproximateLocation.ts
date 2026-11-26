import * as Location from 'expo-location';
import { useCallback, useState } from 'react';

export type LocationStatus = 'idle' | 'locating' | 'denied' | 'unavailable';
export interface ApproximateCoordinates {
  latitude: number;
  longitude: number;
}

// Two decimals is roughly 1 km, so a report never carries a precise point.
export function roundCoordinate(value: number): number {
  return Math.round(value * 100) / 100;
}

// Permission is foreground-only and requested by the caller's tap. Rounded coordinates are
// handed directly to the in-memory draft callback; this hook never stores or logs them.
export function useApproximateLocation(onLocated: (coordinates: ApproximateCoordinates) => void) {
  const [status, setStatus] = useState<LocationStatus>('idle');

  const locate = useCallback(async () => {
    setStatus('locating');
    try {
      const permission = await Location.requestForegroundPermissionsAsync();
      if (permission.status !== 'granted') {
        setStatus('denied');
        return;
      }
      const position = await Location.getCurrentPositionAsync({ accuracy: Location.Accuracy.Balanced });
      onLocated({
        latitude: roundCoordinate(position.coords.latitude),
        longitude: roundCoordinate(position.coords.longitude),
      });
      setStatus('idle');
    } catch {
      setStatus('unavailable');
    }
  }, [onLocated]);

  return { status, locate };
}
