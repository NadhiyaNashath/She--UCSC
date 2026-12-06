import { useCallback, useEffect, useRef, useState } from 'react';
import { randomUUID } from 'expo-crypto';
import type { NativeStackScreenProps } from '@react-navigation/native-stack';
import { useTranslation } from 'react-i18next';
import { ActivityIndicator, ScrollView, StyleSheet, View } from 'react-native';
import { IconButton, Text } from 'react-native-paper';
import { SafeAreaView } from 'react-native-safe-area-context';

import type { RootStackParamList } from '../../../app/navigation/navigation.types';
import { services } from '../../../services';
import { ApiError } from '../../../services/api/ApiError';
import type { FollowupState } from '../../../services/contracts/reporting';
import { AppButton } from '../../../shared/components/AppButton';
import { ChoiceGroup } from '../../../shared/components/ChoiceGroup';
import { InfoNote } from '../../../shared/components/InfoNote';
import { tokens } from '../../../shared/theme/tokens';
import { useAuth } from '../../account/authContext';

type Props = NativeStackScreenProps<RootStackParamList, 'ReportFollowups'>;
type Phase =
  | 'loading' | 'pending' | 'stillPreparing' | 'ready' | 'sending'
  | 'answered' | 'skipped' | 'complete' | 'unavailable' | 'error';

export const FOLLOWUP_POLL_MS = 3000;
export const FOLLOWUP_MAX_POLLS = 10;
// The set changed or closed elsewhere (another device, or already answered): reload it.
const RELOAD_CODES = new Set(['FOLLOWUP_ROUND_CLOSED', 'QUESTION_SET_STALE']);

// Questions come from the backend in the reporter's language; only the surrounding text is translated here.
// Answers are choices only: nothing typed is sent, and nothing is kept after this screen closes.
export function ReportFollowupsScreen({ navigation, route }: Props) {
  const { t } = useTranslation('reporting');
  const { user } = useAuth();
  const reportId = route.params.reportId;
  const [phase, setPhase] = useState<Phase>('loading');
  const [followups, setFollowups] = useState<FollowupState>();
  const [demo, setDemo] = useState(false);
  const [answers, setAnswers] = useState<Record<string, string | undefined>>({});
  const [sendFailed, setSendFailed] = useState(false);
  const [loadNonce, setLoadNonce] = useState(0);
  // One key per question set and action, so a retry after an unclear response is not stored twice.
  const keys = useRef<{ setId?: string; answer?: string; skip?: string }>({});

  const reload = useCallback(() => {
    setPhase('loading');
    setLoadNonce((value) => value + 1);
  }, []);

  useEffect(() => {
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let polls = 0;
    const controller = new AbortController();
    const load = async () => {
      try {
        const result = await services.reports.getReportFollowups(reportId, { userId: user?.id, signal: controller.signal });
        if (cancelled) return;
        setDemo(result.mode === 'demo');
        const state = result.data;
        if (state.state === 'pending') {
          if (polls < FOLLOWUP_MAX_POLLS) {
            polls += 1;
            setPhase('pending');
            timer = setTimeout(() => { void load(); }, FOLLOWUP_POLL_MS);
          } else {
            setPhase('stillPreparing');
          }
          return;
        }
        setFollowups(state);
        if (state.state === 'ready') {
          if (keys.current.setId !== state.question_set_id) {
            keys.current = { setId: state.question_set_id };
            setAnswers({});
          }
          setPhase('ready');
        } else {
          setPhase(state.state);
        }
      } catch {
        if (!cancelled) setPhase('error');
      }
    };
    void load();
    return () => {
      cancelled = true;
      controller.abort();
      if (timer) clearTimeout(timer);
    };
  }, [reportId, user?.id, loadNonce]);

  const send = async (skip: boolean) => {
    if (!followups?.question_set_id || followups.round === undefined) return;
    const chosen = Object.entries(answers)
      .filter((entry): entry is [string, string] => entry[1] !== undefined)
      .map(([question_id, option_id]) => ({ question_id, option_id }));
    if (!skip && chosen.length === 0) return;
    const key = skip
      ? (keys.current.skip ??= randomUUID())
      : (keys.current.answer ??= randomUUID());
    setSendFailed(false);
    setPhase('sending');
    try {
      await services.reports.answerReportFollowups(reportId, {
        question_set_id: followups.question_set_id, round: followups.round,
        skip_round: skip, answers: skip ? [] : chosen,
      }, key, { userId: user?.id });
      setPhase(skip ? 'skipped' : 'answered');
    } catch (error) {
      const code = error instanceof ApiError ? error.reportError?.code : undefined;
      if (code && RELOAD_CODES.has(code)) {
        reload();
        return;
      }
      setSendFailed(true);
      setPhase('ready');
    }
  };

  const answeredCount = Object.values(answers).filter((value) => value !== undefined).length;
  const busy = phase === 'sending';

  return (
    <SafeAreaView style={styles.screen}>
      <ScrollView contentContainerStyle={styles.content}>
        <IconButton icon="arrow-left" accessibilityLabel={t('followups.back')} style={styles.back}
          iconColor={tokens.colors.navy} onPress={() => { navigation.goBack(); }} />
        <Text variant="headlineMedium" accessibilityRole="header" style={styles.title}>{t('followups.title')}</Text>
        {demo ? <InfoNote text={t('followups.demo')} /> : null}

        {phase === 'loading' || phase === 'pending' ? (
          <View style={styles.centre} accessibilityLiveRegion="polite">
            <ActivityIndicator color={tokens.colors.navy} />
            <Text style={styles.muted}>{t(phase === 'pending' ? 'followups.preparing' : 'followups.loading')}</Text>
          </View>
        ) : null}

        {phase === 'stillPreparing' || phase === 'error' ? (
          <View style={styles.section}>
            <InfoNote tone={phase === 'error' ? 'error' : 'neutral'}
              text={t(phase === 'error' ? 'followups.error' : 'followups.stillPreparing')} />
            <AppButton mode="outlined" icon="refresh" onPress={reload}>{t('followups.retry')}</AppButton>
          </View>
        ) : null}

        {phase === 'ready' || phase === 'sending' ? (
          <View style={styles.section}>
            <Text>{t('followups.intro')}</Text>
            <InfoNote icon="shield-check-outline" text={t('followups.optional')} />
            {followups?.questions.map((question) => (
              <ChoiceGroup
                key={question.question_id}
                label={question.prompt}
                options={question.options.map((option) => ({ value: option.option_id, label: option.label }))}
                value={answers[question.question_id]}
                onChange={(value) => {
                  if (busy) return;
                  setAnswers((current) => ({ ...current, [question.question_id]: value }));
                }}
              />
            ))}
            {sendFailed ? <InfoNote tone="error" text={t('followups.sendFailed')} /> : null}
            <AppButton mode="contained" loading={busy} disabled={busy || answeredCount === 0}
              onPress={() => { void send(false); }}>
              {t('followups.submit')}
            </AppButton>
            <AppButton mode="outlined" disabled={busy} onPress={() => { void send(true); }}>
              {t('followups.skip')}
            </AppButton>
          </View>
        ) : null}

        {phase === 'answered' || phase === 'skipped' || phase === 'complete' || phase === 'unavailable' ? (
          <View style={styles.section} accessibilityLiveRegion="polite">
            <InfoNote icon={phase === 'unavailable' ? 'information-outline' : 'check-circle-outline'}
              text={t(`followups.${phase}`)} />
            <AppButton mode="contained" onPress={() => { navigation.goBack(); }}>{t('followups.done')}</AppButton>
          </View>
        ) : null}
      </ScrollView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: tokens.colors.screenBackground },
  content: { padding: tokens.spacing.lg, gap: tokens.spacing.md, flexGrow: 1 },
  section: { gap: tokens.spacing.lg },
  centre: { alignItems: 'center', gap: tokens.spacing.md, paddingVertical: tokens.spacing.xl },
  back: { alignSelf: 'flex-start', marginLeft: -tokens.spacing.sm },
  title: { color: tokens.colors.navy },
  muted: { color: tokens.colors.textSecondary },
});
