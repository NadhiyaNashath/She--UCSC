import type { NativeStackScreenProps } from '@react-navigation/native-stack';
import { useCallback, useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Pressable, StyleSheet, View } from 'react-native';
import { ActivityIndicator, Icon, Text } from 'react-native-paper';

import type { ReportStackParamList } from '../../../app/navigation/navigation.types';
import { useAuth } from '../../account/authContext';
import { AppButton } from '../../../shared/components/AppButton';
import { InfoNote } from '../../../shared/components/InfoNote';
import { StepLayout } from '../../../shared/layouts/StepLayout';
import { tokens } from '../../../shared/theme/tokens';
import { services } from '../../../services';
import type { ConsentNoticeLocale } from '../../../services/contracts/reporting';
import type { DraftConsentNoticeLocale } from '../reportDraftState';
import { useReportingDraft } from '../reportDraft';

type Props = NativeStackScreenProps<ReportStackParamList, 'ReportConsent'>;
const COUNTRY_CODE = 'lk';
const NOTICE_VERSION = 'v1';

function consentLocale(language: string): DraftConsentNoticeLocale {
  const languageCode = language.split('-')[0]?.toLowerCase();
  return languageCode === 'si' || languageCode === 'ta' ? languageCode : 'en';
}

export function ReportConsentScreen({ navigation }: Props) {
  const { t, i18n } = useTranslation('reporting');
  const { t: tc } = useTranslation();
  const { user } = useAuth();
  const { draft, updateDraft } = useReportingDraft();
  const locale = consentLocale(i18n.resolvedLanguage ?? i18n.language);
  const [notice, setNotice] = useState<ConsentNoticeLocale>();
  const [isDemo, setIsDemo] = useState(false);
  const [isLoading, setIsLoading] = useState(true);
  const [loadFailed, setLoadFailed] = useState(false);
  const requestRef = useRef<AbortController | undefined>(undefined);
  const updateDraftRef = useRef(updateDraft);
  updateDraftRef.current = updateDraft;

  const loadNotice = useCallback(async () => {
    requestRef.current?.abort();
    const controller = new AbortController();
    requestRef.current = controller;
    setNotice(undefined);
    setIsDemo(false);
    setIsLoading(true);
    setLoadFailed(false);

    try {
      const result = await services.reports.getConsentNotice(
        COUNTRY_CODE,
        NOTICE_VERSION,
        locale,
        { signal: controller.signal },
      );
      if (controller.signal.aborted) return;
      setNotice(result.data);
      setIsDemo(result.mode === 'demo');
      updateDraftRef.current({
        consentNoticeVersion: NOTICE_VERSION,
        consentNoticeLocale: locale,
        consentNotice: result.data,
      });
    } catch {
      if (!controller.signal.aborted) setLoadFailed(true);
    } finally {
      if (!controller.signal.aborted) setIsLoading(false);
    }
  }, [locale]);

  useEffect(() => {
    if (!user) return;
    void loadNotice();
    return () => { requestRef.current?.abort(); };
  }, [loadNotice, user?.id]);

  const chooseConsent = (consentChoice: 'anonymous' | 'share_identity') => {
    updateDraft({ consentChoice });
  };

  return (
    <StepLayout
      step={{ current: 4, total: 5 }}
      title={t('consent.title')}
      subtitle={t('consent.subtitle')}
      footer={(
        <>
          <AppButton mode="outlined" style={styles.flex} onPress={() => { navigation.goBack(); }}>
            {tc('back')}
          </AppButton>
          <AppButton
            mode="contained"
            style={styles.flex}
            disabled={isLoading || loadFailed || !notice}
            onPress={() => { navigation.navigate('ReportReview'); }}
          >
            {tc('next')}
          </AppButton>
        </>
      )}
    >
      {isLoading ? (
        <View accessibilityLiveRegion="polite" style={styles.status}>
          <ActivityIndicator color={tokens.colors.navy} />
          <Text variant="bodyLarge" style={styles.statusText}>{t('consent.loading')}</Text>
        </View>
      ) : null}

      {loadFailed ? (
        <View style={styles.failure}>
          <InfoNote icon="information-outline" text={t('consent.loadFailed')} />
          <AppButton mode="outlined" onPress={() => { void loadNotice(); }}>
            {t('consent.retry')}
          </AppButton>
        </View>
      ) : null}

      {notice ? (
        <View style={styles.noticeContent}>
          {isDemo ? <InfoNote icon="information-outline" text={t('consent.demoOnly')} /> : null}
          <Text variant="titleLarge" style={styles.noticeTitle} accessibilityRole="header">{notice.title}</Text>
          <Text variant="bodyLarge" style={styles.noticeText}>{notice.intro}</Text>

          <View accessibilityRole="radiogroup" accessibilityLabel={notice.title} style={styles.choices}>
            <Pressable
              accessibilityRole="radio"
              accessibilityLabel={notice.option_anonymous_label}
              accessibilityHint={notice.option_anonymous_text}
              accessibilityState={{ checked: draft.consentChoice === 'anonymous' }}
              onPress={() => { chooseConsent('anonymous'); }}
              style={({ pressed }) => [
                styles.choice,
                draft.consentChoice === 'anonymous' && styles.selectedChoice,
                pressed && styles.pressedChoice,
              ]}
            >
              <Icon
                source={draft.consentChoice === 'anonymous' ? 'radiobox-marked' : 'radiobox-blank'}
                size={26}
                color={tokens.colors.navy}
              />
              <View style={styles.choiceCopy}>
                <Text variant="titleMedium" style={styles.choiceTitle}>{notice.option_anonymous_label}</Text>
                <Text variant="bodyMedium" style={styles.choiceText}>{notice.option_anonymous_text}</Text>
              </View>
            </Pressable>

            <Pressable
              accessibilityRole="radio"
              accessibilityLabel={notice.option_share_label}
              accessibilityHint={notice.option_share_text}
              accessibilityState={{ checked: draft.consentChoice === 'share_identity' }}
              onPress={() => { chooseConsent('share_identity'); }}
              style={({ pressed }) => [
                styles.choice,
                draft.consentChoice === 'share_identity' && styles.selectedChoice,
                pressed && styles.pressedChoice,
              ]}
            >
              <Icon
                source={draft.consentChoice === 'share_identity' ? 'radiobox-marked' : 'radiobox-blank'}
                size={26}
                color={tokens.colors.navy}
              />
              <View style={styles.choiceCopy}>
                <Text variant="titleMedium" style={styles.choiceTitle}>{notice.option_share_label}</Text>
                <Text variant="bodyMedium" style={styles.choiceText}>{notice.option_share_text}</Text>
              </View>
            </Pressable>
          </View>

          <Text variant="bodyMedium" style={styles.noticeFooter}>{notice.footer}</Text>
        </View>
      ) : null}
    </StepLayout>
  );
}

const styles = StyleSheet.create({
  flex: { flex: 1 },
  status: { flexDirection: 'row', alignItems: 'center', gap: tokens.spacing.md, paddingVertical: tokens.spacing.lg },
  statusText: { flex: 1, color: tokens.colors.textSecondary },
  failure: { gap: tokens.spacing.md },
  noticeContent: { gap: tokens.spacing.md },
  noticeTitle: { color: tokens.colors.navy },
  noticeText: { color: tokens.colors.textPrimary },
  choices: { gap: tokens.spacing.md },
  choice: {
    minHeight: 112,
    flexDirection: 'row',
    alignItems: 'flex-start',
    gap: tokens.spacing.md,
    padding: tokens.spacing.lg,
    borderRadius: tokens.radii.md,
    borderWidth: 1,
    borderColor: tokens.colors.border,
    backgroundColor: tokens.colors.surface,
  },
  selectedChoice: { borderWidth: 2, borderColor: tokens.colors.navy, backgroundColor: tokens.colors.mintLight },
  pressedChoice: { opacity: 0.75 },
  choiceCopy: { flex: 1, gap: tokens.spacing.xs },
  choiceTitle: { color: tokens.colors.textPrimary },
  choiceText: { color: tokens.colors.textSecondary },
  noticeFooter: { color: tokens.colors.textSecondary },
});
