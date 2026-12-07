import { useEffect, useRef, useState } from 'react';
import { StyleSheet, useWindowDimensions, View } from 'react-native';
import MapView, { Circle, Marker, Polyline } from 'react-native-maps';

import { mapsConfig, type MapConfiguration } from '../../../config/maps';
import type { Coordinate, Hotspot, Route } from '../../../services/contracts';
import { tokens } from '../../../shared/theme/tokens';
import { hotspotFill, hotspotMarkerColor } from '../constants/issueTypes';
import { palette } from '../constants/palette';
import { closeUpOn, frameAreas } from '../utils/frameAreas';
import { HelpPointPin, HotspotCountLabel, LivePositionDot, RouteDurationLabel } from './MapLabels';

// A police station near the chosen route, with its name and distance already in words.
export interface MapHelpPoint {
  key: string;
  coordinate: Coordinate;
  title: string;
  description: string;
}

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
  // The area whose card is open, drawn to stand out.
  selectedHotspotId?: string | null;
  onRoutePress: (routeId: string) => void;
  // The traveller's own position during a live journey. Never stored here.
  livePosition?: Coordinate | null;
  liveAccuracyMeters?: number | null;
  liveLabel?: string;
  // The journey being followed, drawn when no compared routes are on screen.
  followedPath?: Coordinate[] | null;
  // Start view from the country record; the built-in default until it loads.
  initialRegion?: MapConfiguration['initialRegion'];
  // Police stations near the selected route only, so the map stays readable.
  helpPoints?: MapHelpPoint[];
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
  selectedHotspotId = null,
  onRoutePress,
  livePosition = null,
  liveAccuracyMeters = null,
  liveLabel,
  followedPath = null,
  initialRegion = mapsConfig.initialRegion,
  helpPoints = [],
}: SafetyMapCanvasProps) {
  const mapRef = useRef<MapView | null>(null);
  // Under half the screen, so what follows the map comes into view.
  const { height: screenHeight } = useWindowDimensions();
  const mapHeight = Math.round(Math.max(360, Math.min(450, screenHeight * 0.46)));
  // The country's view arrives after mount. Move to it once, but only while
  // nothing else has framed the map: routes always take over the camera.
  const hasRoutes = routes.length > 0;
  const framedAreas = useRef(false);
  // How wide the map currently shows, kept for deciding whether a tap zooms.
  const viewSpan = useRef<number | null>(null);
  const pressHotspot = (hotspot: Hotspot) => {
    onHotspotPress(hotspot);
    const closer = closeUpOn(hotspot, viewSpan.current);
    if (closer) mapRef.current?.animateToRegion?.(closer, 450);
  };
  useEffect(() => {
    if (!hasRoutes && !framedAreas.current) mapRef.current?.animateToRegion?.(initialRegion, 0);
  }, [initialRegion, hasRoutes]);
  // A marker with custom contents must redraw while it mounts, then stop:
  // leaving tracking on re-rasterises every label on each frame and stutters.
  // Tracking is derived from whether this set of labels has settled yet, so
  // changing the labels starts it again without a render-time state write.
  const labelSignature = `${hotspots.length}|${routes.length}|${selectedRouteId ?? ''}|${selectedHotspotId ?? ''}|${helpPoints.length}`;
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
      // Room at the foot for the start button.
      edgePadding: { top: 48, right: 48, bottom: 80, left: 48 },
      animated: true,
    });
  }, [routes]);

  return (
    <View style={[styles.container, { height: mapHeight }]}>
      <MapView
        ref={mapRef}
        style={styles.map}
        initialRegion={initialRegion}
        testID="safety-map"
        // Android's own buttons would sit under the start button.
        toolbarEnabled={false}
        onRegionChangeComplete={(region) => { viewSpan.current = region.longitudeDelta; }}
      >
        {/* The key changes with the selection: iOS does not redraw a circle's colours. */}
        {hotspots.map((hotspot) => {
          const selected = hotspot.id === selectedHotspotId;
          return (
            <Circle
              key={`area-${hotspot.id}-${selected ? 'selected' : 'plain'}`}
              center={hotspot.center}
              radius={hotspot.radiusM}
              fillColor={selected ? `${palette.coral}80` : hotspotFill(hotspot.intensity)}
              strokeColor={selected ? palette.navy : tokens.colors.map.areaOutline}
              strokeWidth={selected ? 4 : 1}
              zIndex={selected ? 2 : 1}
            />
          );
        })}

        {/* One marker per aggregated area, showing how many reports are behind
            it. Individual reports are never plotted. */}
        {hotspots.map((hotspot) => {
          const selected = hotspot.id === selectedHotspotId;
          return (
            <Marker
              key={`marker-${hotspot.id}`}
              coordinate={hotspot.center}
              // No native bubble: tapping shows the area's own card on the map.
              accessibilityLabel={hotspotLabel(hotspot)}
              accessibilityState={{ selected }}
              anchor={{ x: 0.5, y: 0.5 }}
              tracksViewChanges={tracksLabels}
              zIndex={selected ? 6 : 3}
              onPress={() => pressHotspot(hotspot)}
            >
              <HotspotCountLabel
                count={hotspot.reportCount}
                color={hotspotMarkerColor(hotspot)}
                selected={selected}
              />
            </Marker>
          );
        })}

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

        {/* Places to ask for help, not a measure of risk: a native bubble names each. */}
        {helpPoints.map((point) => (
          <Marker
            key={`help-${point.key}`}
            testID="help-point"
            coordinate={point.coordinate}
            title={point.title}
            description={point.description}
            accessibilityLabel={`${point.title}, ${point.description}`}
            anchor={{ x: 0.5, y: 0.5 }}
            tracksViewChanges={tracksLabels}
            zIndex={4}
          >
            <HelpPointPin />
          </Marker>
        ))}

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
  // Rounded, with no frame: the map is its own shape.
  container: {
    borderRadius: tokens.radii.lg,
    overflow: 'hidden',
    backgroundColor: tokens.colors.mintSoft,
  },
  map: { flex: 1 },
});
