import type { NativeStackScreenProps } from '@react-navigation/native-stack';
import { useCallback, useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Pressable, StyleSheet, View } from 'react-native';
import MapView, { Marker, type LatLng } from 'react-native-maps';
import { HelperText, Icon, Text, TextInput } from 'react-native-paper';

import type { ReportStackParamList } from '../../../app/navigation/navigation.types';
import { AppButton } from '../../../shared/components/AppButton';
import { InfoNote } from '../../../shared/components/InfoNote';
import { StepLayout } from '../../../shared/layouts/StepLayout';
import { tokens } from '../../../shared/theme/tokens';
import { services } from '../../../services';
import { reportTimeSchema } from '../../../services/contracts/reporting';
import { districts } from '../districts';
import { useApproximateLocation } from '../hooks/useApproximateLocation';
import { suggestLocation } from '../placeHints';
import { useReportingDraft } from '../reportDraft';

type Props = NativeStackScreenProps<ReportStackParamList, 'ReportWhen'>;
const REPORT_TIME_ZONE = 'Asia/Colombo';
const CLOCK_TIME_PATTERN = /^(?:[01][0-9]|2[0-3]):[0-5][0-9]$/;
const APP_LANGUAGES = ['en', 'si', 'ta'] as const;
// Descriptions already used for a suggestion, so one that was removed or replaced is not
// suggested again when she comes back to this step.
const suggestedFor = new Set<string>();


function isCalendarDate(value: string): boolean {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value) || value.slice(0, 4) === '0000') return false;
  const parsed = new Date(`${value}T00:00:00Z`);
  return Number.isFinite(parsed.getTime()) && parsed.toISOString().slice(0, 10) === value;
}

function todayInColombo(now: number = Date.now()): string {
  const parts = new Intl.DateTimeFormat('en-CA', {
    timeZone: REPORT_TIME_ZONE,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).formatToParts(new Date(now));
  const part = (type: 'year' | 'month' | 'day') => parts.find((entry) => entry.type === type)?.value ?? '';
  return `${part('year')}-${part('month')}-${part('day')}`;
}

export function ReportWhenScreen({ navigation }: Props) {
  const { t, i18n } = useTranslation('reporting');
  const { t: tc } = useTranslation();
  const { draft, updateDraft } = useReportingDraft();
  const [exactTimeOpen, setExactTimeOpen] = useState(false);
  // Set while the selected location is the one suggested from the description.
  const [suggested, setSuggested] = useState<string | null>(null);
  // True once she has moved the pin on the map herself.
  const [movedOnMap, setMovedOnMap] = useState(false);
  // Changes whenever the location is set from outside the inline map, so the map re-centres on it;
  // moving the pin on the map itself leaves it, so the map does not jump while she adjusts.
  const [mapKey, setMapKey] = useState(0);
  const locationRef = useRef(draft.location);
  useEffect(() => { locationRef.current = draft.location; }, [draft.location]);
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; };
  }, []);

  const onLocated = useCallback(({ latitude, longitude }: { latitude: number; longitude: number }) => {
    setSuggested(null);
    setMovedOnMap(false);
    setMapKey((key) => key + 1);
    updateDraft({ location: { kind: 'approximate', latitude, longitude } });
  }, [updateDraft]);
  const { status, locate } = useApproximateLocation(onLocated);

  // Pre-select an approximate location from the description; only the place phrase is searched.
  useEffect(() => {
    const text = draft.confirmedText.trim();
    const key = `${draft.draftId}:${text}`;
    if (!text || locationRef.current || suggestedFor.has(key)) return;
    suggestedFor.add(key);
    const names: Record<string, string[]> = {};
    for (const { id } of districts) {
      names[id] = APP_LANGUAGES
        .map((language) => i18n.getResource(language, 'reporting', `districts.${id}`) as string | undefined)
        .filter((name): name is string => Boolean(name));
    }
    const language = APP_LANGUAGES.find((code) => i18n.language.startsWith(code)) ?? 'en';
    void suggestLocation(text, (query) => services.places.searchPlaces({ query, limit: 3, lang: language }), names)
      .then((found) => {
        if (!found || !mounted.current || locationRef.current) return;
        // The pin sits on the named place; the server coarsens it to the 1 km grid on submit.
        updateDraft({ location: { kind: 'approximate', latitude: found.latitude, longitude: found.longitude } });
        setMovedOnMap(false);
        setMapKey((key) => key + 1);
        setSuggested(found.placeName ?? t('when.selectedDistrict', { district: t(`districts.${found.districtId}`) }));
      })
      .catch(() => undefined);
  }, [draft.draftId, draft.confirmedText, i18n, t, updateDraft]);


  const today = todayInColombo();
  const validDate = !draft.date || isCalendarDate(draft.date);
  const futureDate = Boolean(draft.date && validDate && draft.date > today);
  const validClockTime = !draft.clockTime || CLOCK_TIME_PATTERN.test(draft.clockTime);
  const parsedTiming = reportTimeSchema.safeParse({
    period: draft.timePeriod,
    date: draft.date,
    clock_time: draft.clockTime,
    timezone: draft.clockTime ? REPORT_TIME_ZONE : undefined,
  });
  const validTime = parsedTiming.success && validDate && !futureDate && validClockTime;
  const location = draft.location;
  const locationLabel = location
    ? (suggested ? t('when.suggestedSelected', { place: suggested })
      : movedOnMap ? t('when.selectedOnMap') : t('when.selectedApproximate'))
    : undefined;
  // She moved the pin herself: it is now her choice, not the suggestion.
  const movePin = (coordinate: LatLng) => {
    setSuggested(null);
    setMovedOnMap(true);
    updateDraft({ location: { kind: 'approximate', latitude: coordinate.latitude, longitude: coordinate.longitude } });
  };

  const openSos = () => { navigation.getParent()?.getParent()?.navigate('Sos'); };

  return (
    <StepLayout
      step={{ current: 3, total: 5 }}
      title={t('when.title')}
      footer={(
        <>
          <AppButton mode="outlined" style={styles.flex} onPress={() => { navigation.goBack(); }}>
            {tc('back')}
          </AppButton>
          <AppButton
            mode="contained"
            style={styles.flex}
            disabled={!validTime}
            onPress={() => { navigation.navigate('ReportConsent'); }}
          >
            {tc('next')}
          </AppButton>
        </>
      )}
    >
      <Pressable
        accessibilityRole="button"
        accessibilityState={{ expanded: exactTimeOpen }}
        onPress={() => { setExactTimeOpen((open) => !open); }}
        style={styles.exactToggle}
      >
        <Text variant="titleSmall" style={styles.exactToggleText}>
          {t(exactTimeOpen ? 'when.hideExact' : 'when.addExact')}
        </Text>
        <Icon source={exactTimeOpen ? 'chevron-up' : 'chevron-down'} size={22} color={tokens.colors.navy} />
      </Pressable>

      {exactTimeOpen ? (
        <View style={styles.exactFields}>
          <TextInput
            mode="outlined"
            label={t('when.dateLabel')}
            placeholder={t('when.datePlaceholder')}
            value={draft.date ?? ''}
            maxLength={10}
            onChangeText={(date) => { updateDraft({ date: date || undefined }); }}
          />
          {draft.date && !validDate ? (
            <HelperText type="error" visible>{t('when.invalidDate')}</HelperText>
          ) : null}
          {futureDate ? <HelperText type="error" visible>{t('when.futureDate')}</HelperText> : null}
          <TextInput
            mode="outlined"
            label={t('when.clockLabel')}
            placeholder={t('when.clockPlaceholder')}
            value={draft.clockTime ?? ''}
            maxLength={5}
            onChangeText={(clockTime) => { updateDraft({ clockTime: clockTime || undefined }); }}
          />
          {draft.clockTime && !validClockTime ? (
            <HelperText type="error" visible>{t('when.invalidClock')}</HelperText>
          ) : null}
          <Text variant="bodySmall" style={styles.timeZone}>{t('when.timezoneLabel')}</Text>
        </View>
      ) : null}

      <View style={styles.where}>
        <Text variant="titleMedium" style={styles.heading} accessibilityRole="header">{t('when.whereLabel')}</Text>
        <InfoNote text={t('when.locationOptional')} />

        {locationLabel ? (
          <View style={styles.selected}>
            <Text variant="bodyLarge" style={styles.selectedText}>{locationLabel}</Text>
            <AppButton mode="text" compact onPress={() => {
              setSuggested(null);
              setMovedOnMap(false);
              updateDraft({ location: undefined });
            }}>
              {t('when.remove')}
            </AppButton>
          </View>
        ) : null}
        {location && suggested ? <InfoNote text={t('when.suggestedNote')} /> : null}
        {location?.kind === 'approximate' ? (
          <View style={styles.mapBox}>
            <MapView
              key={mapKey}
              style={styles.map}
              accessibilityLabel={t('when.mapLabel')}
              initialRegion={{ latitude: location.latitude, longitude: location.longitude,
                latitudeDelta: 0.02, longitudeDelta: 0.02 }}
              onPress={(event: { nativeEvent: { coordinate: LatLng } }) => { movePin(event.nativeEvent.coordinate); }}
            >
              <Marker
                coordinate={{ latitude: location.latitude, longitude: location.longitude }}
                draggable
                onDragEnd={(event: { nativeEvent: { coordinate: LatLng } }) => { movePin(event.nativeEvent.coordinate); }}
              />
            </MapView>
            <Text variant="bodySmall" style={styles.mapHint}>{t('when.mapHint')}</Text>
          </View>
        ) : null}

        <View style={styles.locationOptions}>
          <AppButton
            mode="outlined"
            icon="crosshairs-gps"
            loading={status === 'locating'}
            disabled={status === 'locating'}
            onPress={() => { void locate(); }}
          >
            {status === 'locating' ? t('when.locating') : t('when.useCurrent')}
          </AppButton>
          <AppButton mode="outlined" icon="map-marker-outline" onPress={() => {
            navigation.navigate('ReportLocationPicker', {
              initial: location?.kind === 'approximate' ? { latitude: location.latitude, longitude: location.longitude } : undefined,
              onSelect: (c) => {
                setSuggested(null);
                setMovedOnMap(true);
                setMapKey((key) => key + 1);
                updateDraft({ location: { kind: 'approximate', latitude: c.latitude, longitude: c.longitude } });
              },
            });
          }}>
            {location ? t('when.openLargerMap') : t('when.pickLocation', 'Pick incident location')}
          </AppButton>
          <AppButton mode="text" onPress={openSos}>{t('when.openSos')}</AppButton>
        </View>

        {status === 'denied' ? <InfoNote text={t('when.denied')} /> : null}
        {status === 'unavailable' ? <InfoNote text={t('when.unavailable')} /> : null}
      </View>

    </StepLayout>
  );
}

const styles = StyleSheet.create({
  flex: { flex: 1 },
  exactToggle: {
    minHeight: tokens.touchTarget,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    paddingHorizontal: tokens.spacing.md,
    borderRadius: tokens.radii.sm,
    backgroundColor: tokens.colors.surface,
  },
  exactToggleText: { color: tokens.colors.navy },
  exactFields: { gap: tokens.spacing.xs },
  timeZone: { color: tokens.colors.textSecondary },
  where: { gap: tokens.spacing.sm },
  heading: { color: tokens.colors.textPrimary },
  locationOptions: { gap: tokens.spacing.xs },
  selected: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: tokens.spacing.sm,
    padding: tokens.spacing.md,
    borderRadius: tokens.radii.sm,
    borderWidth: 2,
    borderColor: tokens.colors.navy,
    backgroundColor: tokens.colors.mintLight,
  },
  selectedText: { flex: 1, color: tokens.colors.textPrimary },
  mapBox: { gap: tokens.spacing.xs },
  map: { height: 220, borderRadius: tokens.radii.sm, overflow: 'hidden' },
  mapHint: { color: tokens.colors.textSecondary },
});
