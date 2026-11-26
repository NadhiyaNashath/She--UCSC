import type { NativeStackScreenProps } from '@react-navigation/native-stack';
import { useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Pressable, StyleSheet, View } from 'react-native';
import { HelperText, Icon, Text, TextInput } from 'react-native-paper';

import type { ReportStackParamList } from '../../../app/navigation/navigation.types';
import { AppButton } from '../../../shared/components/AppButton';
import { ChoiceGroup } from '../../../shared/components/ChoiceGroup';
import { InfoNote } from '../../../shared/components/InfoNote';
import { StepLayout } from '../../../shared/layouts/StepLayout';
import { tokens } from '../../../shared/theme/tokens';
import { reportTimeSchema } from '../../../services/contracts/reporting';
import type { DistrictId } from '../districts';
import { DistrictPicker } from '../components/DistrictPicker';
import { useApproximateLocation } from '../hooks/useApproximateLocation';
import { useReportingDraft } from '../reportDraft';
import type { DraftTimePeriod } from '../reportDraftState';

type Props = NativeStackScreenProps<ReportStackParamList, 'ReportWhen'>;
const REPORT_TIME_ZONE = 'Asia/Colombo';
const CLOCK_TIME_PATTERN = /^(?:[01][0-9]|2[0-3]):[0-5][0-9]$/;

const timePeriods: Array<{ value: DraftTimePeriod; labelKey: string }> = [
  { value: 'morning', labelKey: 'morning' },
  { value: 'afternoon', labelKey: 'afternoon' },
  { value: 'evening', labelKey: 'evening' },
  { value: 'night', labelKey: 'night' },
  { value: 'late_night', labelKey: 'late_night' },
  { value: 'unknown', labelKey: 'unknown' },
];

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
  const { t } = useTranslation('reporting');
  const { t: tc } = useTranslation();
  const { draft, updateDraft } = useReportingDraft();
  const [pickerOpen, setPickerOpen] = useState(false);
  const [exactTimeOpen, setExactTimeOpen] = useState(false);

  const onLocated = useCallback(({ latitude, longitude }: { latitude: number; longitude: number }) => {
    updateDraft({ location: { kind: 'approximate', latitude, longitude } });
  }, [updateDraft]);
  const { status, locate } = useApproximateLocation(onLocated);

  useEffect(() => {
    if (status === 'denied') setPickerOpen(true);
  }, [status]);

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
  const selectedDistrict = location?.kind === 'district' ? location.districtId : undefined;
  const locationLabel = location?.kind === 'district'
    ? t('when.selectedDistrict', { district: t(`districts.${location.districtId}`) })
    : location
      ? t('when.selectedApproximate')
      : undefined;

  const openSos = () => { navigation.getParent()?.getParent()?.navigate('Sos'); };
  const selectDistrict = (districtId: DistrictId) => {
    updateDraft({ location: { kind: 'district', districtId } });
    setPickerOpen(false);
  };

  return (
    <StepLayout
      step={{ current: 3, total: 5 }}
      title={t('when.title')}
      subtitle={t('when.subtitle')}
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
      <ChoiceGroup<DraftTimePeriod>
        label={t('when.whenLabel')}
        options={timePeriods.map(({ value, labelKey }) => ({ value, label: t(`when.options.${labelKey}`) }))}
        value={draft.timePeriod}
        onChange={(timePeriod) => { updateDraft({ timePeriod: timePeriod ?? 'unknown' }); }}
      />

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
        <InfoNote text={t('when.approximationNote')} />
        <InfoNote text={t('when.locationOptional')} />

        {locationLabel ? (
          <View style={styles.selected}>
            <Text variant="bodyLarge" style={styles.selectedText}>{locationLabel}</Text>
            <AppButton mode="text" compact onPress={() => { updateDraft({ location: undefined }); }}>
              {t('when.remove')}
            </AppButton>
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
          <AppButton mode="outlined" icon="map-marker-outline" onPress={() => { setPickerOpen(true); }}>
            {t('when.pickDistrict')}
          </AppButton>
          <AppButton mode="text" onPress={openSos}>{t('when.openSos')}</AppButton>
        </View>

        {status === 'denied' ? <InfoNote text={t('when.denied')} /> : null}
        {status === 'unavailable' ? <InfoNote text={t('when.unavailable')} /> : null}
      </View>

      <DistrictPicker
        visible={pickerOpen}
        selected={selectedDistrict}
        notice={status === 'denied' ? t('when.denied') : undefined}
        onSelect={selectDistrict}
        onClose={() => { setPickerOpen(false); }}
        onOpenSos={openSos}
      />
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
});
