import { useEffect, useRef, useState } from 'react';
import { StyleSheet, View } from 'react-native';
import MapView, { Circle, Marker, Polyline } from 'react-native-maps';

import { mapsConfig, type MapConfiguration } from '../../../config/maps';
import type { Coordinate, Hotspot, Route } from '../../../services/contracts';
import { tokens } from '../../../shared/theme/tokens';
import { hotspotFill, hotspotMarkerColor } from '../constants/issueTypes';
import { frameAreas } from '../utils/frameAreas';
import { HotspotCountLabel, LivePositionDot, RouteDurationLabel } from './MapLabels';

interface SafetyMapCanvasProps {
  hotspots: Hotspot[];
  routes: Route[];
  selectedRouteId: string | null;
  origin: Coordinate | null;
  destination: Coordinate | null;
  originLabel: string;
  destinationLabel: string;
  hotspotLabel: (hotspot: Hotspot) => string;
  routeLabel: (route: Route) => string;
  onHotspotPress: (hotspot: Hotspot) => void;
  onRoutePress: (routeId: string) => void;
  // The traveller's own position during a live journey. Never stored here.
  livePosition?: Coordinate | null;
  liveAccuracyMeters?: number | null;
  liveLabel?: string;
  // The journey being followed, drawn when no compared routes are on screen.
  followedPath?: Coordinate[] | null;
  // Start view from the country record; the built-in default until it loads.
  initialRegion?: MapConfiguration['initialRegion'];
}

export function SafetyMapCanvas({
  hotspots,
  routes,
  selectedRouteId,
  origin,
  destination,
  originLabel,
  destinationLabel,
  hotspotLabel,
  routeLabel,
  onHotspotPress,
  onRoutePress,
  livePosition = null,
  liveAccuracyMeters = null,
  liveLabel,
  followedPath = null,
  initialRegion = mapsConfig.initialRegion,
}: SafetyMapCanvasProps) {
  const mapRef = useRef<MapView | null>(null);
  // The country's view arrives after mount. Move to it once, but only while
  // nothing else has framed the map: routes always take over the camera.
  const hasRoutes = routes.length > 0;
  const framedAreas = useRef(false);
  useEffect(() => {
    if (!hasRoutes && !framedAreas.current) mapRef.current?.animateToRegion?.(initialRegion, 0);
  }, [initialRegion, hasRoutes]);
  // A marker with custom contents must redraw while it mounts, then stop:
  // leaving tracking on re-rasterises every label on each frame and stutters.
  // Tracking is derived from whether this set of labels has settled yet, so
  // changing the labels starts it again without a render-time state write.
  const labelSignature = `${hotspots.length}|${routes.length}|${selectedRouteId ?? ''}`;
  const [settledSignature, setSettledSignature] = useState<string | null>(null);
  const tracksLabels = settledSignature !== labelSignature;

  useEffect(() => {
    const timer = setTimeout(() => setSettledSignature(labelSignature), 1200);
    return () => clearTimeout(timer);
  }, [labelSignature]);

  // Open framed on the reported areas rather than a fixed centre that leaves
  // most of them off screen. Once only: after that the viewer is in charge.
  useEffect(() => {
    const frame = frameAreas(hotspots);
    if (framedAreas.current || !frame || routes.length > 0) return;
    framedAreas.current = true;
    mapRef.current?.fitToCoordinates?.(frame, {
      edgePadding: { top: 48, right: 48, bottom: 48, left: 48 },
      animated: false,
    });
  }, [hotspots, routes.length]);

  // Keep the moving dot in view during a live journey.
  useEffect(() => {
    if (!livePosition) return;
    mapRef.current?.animateCamera?.({ center: livePosition }, { duration: 600 });
  }, [livePosition]);

  // Frame the journey once routes arrive, the way a map app zooms to fit.
  useEffect(() => {
    const points = routes.flatMap((route) => route.geometry);
    if (points.length < 2) return;
    mapRef.current?.fitToCoordinates?.(points, {
      edgePadding: { top: 48, right: 48, bottom: 48, left: 48 },
      animated: true,
    });
  }, [routes]);

  return (
    <View style={styles.container}>
      <MapView
        ref={mapRef}
        style={styles.map}
        initialRegion={initialRegion}
        testID="safety-map"
      >
        {hotspots.map((hotspot) => (
          <Circle
            key={`area-${hotspot.id}`}
            center={hotspot.center}
            radius={hotspot.radiusM}
            fillColor={hotspotFill(hotspot.intensity)}
            strokeColor={tokens.colors.map.areaOutline}
            strokeWidth={1}
          />
        ))}

        {/* One marker per aggregated area, showing how many reports are behind
            it. Individual reports are never plotted. */}
        {hotspots.map((hotspot) => (
          <Marker
            key={`marker-${hotspot.id}`}
            coordinate={hotspot.center}
            // No native bubble: tapping shows the area's own card on the map.
            accessibilityLabel={hotspotLabel(hotspot)}
            anchor={{ x: 0.5, y: 0.5 }}
            tracksViewChanges={tracksLabels}
            onPress={() => onHotspotPress(hotspot)}
          >
            <HotspotCountLabel
              count={hotspot.reportCount}
              color={hotspotMarkerColor(hotspot)}
            />
          </Marker>
        ))}

        {/* Unselected routes stay visible so their issues can be compared, and
            the selected one is drawn last so it sits on top. */}
        {[...routes]
          .sort((a, b) => Number(a.id === selectedRouteId) - Number(b.id === selectedRouteId))
          .map((route) => (
            <Polyline
              key={route.id}
              coordinates={route.geometry}
              tappable
              onPress={() => onRoutePress(route.id)}
              strokeWidth={route.id === selectedRouteId ? 7 : 4}
              strokeColor={
                route.id === selectedRouteId ? tokens.colors.map.route : tokens.colors.map.routeAlternative
              }
            />
          ))}

        {routes.length === 0 && followedPath ? (
          <Polyline coordinates={followedPath} strokeWidth={6} strokeColor={tokens.colors.map.route} />
        ) : null}

        {/* Walking time sits on each route, as on a familiar map. */}
        {routes.map((route) => {
          const midpoint = route.geometry[Math.floor(route.geometry.length / 2)];
          if (!midpoint) return null;
          return (
            <Marker
              key={`duration-${route.id}`}
              coordinate={midpoint}
              anchor={{ x: 0.5, y: 0.5 }}
              tracksViewChanges={tracksLabels}
              title={routeLabel(route)}
              onPress={() => onRoutePress(route.id)}
            >
              <RouteDurationLabel
                minutes={Math.max(1, Math.round(route.durationSeconds / 60))}
                extraMinutes={Math.round(route.extraDurationSeconds / 60)}
                selected={route.id === selectedRouteId}
              />
            </Marker>
          );
        })}

        {/* The accuracy ring is drawn, so a wide fix is never read as a precise one. */}
        {livePosition && liveAccuracyMeters ? (
          <Circle
            center={livePosition}
            radius={liveAccuracyMeters}
            fillColor={`${tokens.colors.map.route}22`}
            strokeColor={`${tokens.colors.map.route}66`}
            strokeWidth={1}
          />
        ) : null}
        {livePosition ? (
          <Marker
            testID="live-position"
            coordinate={livePosition}
            title={liveLabel}
            anchor={{ x: 0.5, y: 0.5 }}
            tracksViewChanges={false}
            zIndex={10}
          >
            <LivePositionDot />
          </Marker>
        ) : null}

        {origin ? <Marker coordinate={origin} title={originLabel} pinColor={tokens.colors.mintDeep} /> : null}
        {destination ? (
          <Marker coordinate={destination} title={destinationLabel} pinColor={tokens.colors.map.destination} />
        ) : null}
      </MapView>
    </View>
  );
}

const styles = StyleSheet.create({
  // A mint frame ties the map to the planner above it.
  container: {
    height: 500,
    borderRadius: tokens.radii.lg,
    borderWidth: 4,
    borderColor: tokens.colors.mint,
    overflow: 'hidden',
    backgroundColor: tokens.colors.mintSoft,
  },
  map: { flex: 1 },
});
