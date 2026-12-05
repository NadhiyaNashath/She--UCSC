import { useFocusEffect } from '@react-navigation/native';
import type { NativeStackScreenProps } from '@react-navigation/native-stack';
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { StyleSheet, View } from 'react-native';
import { ActivityIndicator, Card, Dialog, Portal, Text } from 'react-native-paper';

import type { ReportStackParamList } from '../../../app/navigation/navigation.types';
import { ApiError, type ApiValidationIssue } from '../../../services/api/ApiError';
import { services } from '../../../services';
import type { CreateReportRequest, PreparationResponse, PrepareReportRequest, ReportReceipt } from '../../../services/contracts/reporting';
import { AppButton } from '../../../shared/components/AppButton';
import { ChoiceGroup } from '../../../shared/components/ChoiceGroup';
import { InfoNote } from '../../../shared/components/InfoNote';
import { StepLayout } from '../../../shared/layouts/StepLayout';
import { tokens } from '../../../shared/theme/tokens';
import { useAuth } from '../../account/authContext';
import {
  getUsablePreparedResult,
  createDeviceUuid,
  ReportDraftError,
  type ReportingDraft,
  type ReportingReceiptSummary,
} from '../reportDraftState';
import { useReportingDraft } from '../reportDraft';
import { hasReportRepetition } from '../reportRepetition';
import { reportContext } from '../reportContext';

type Props = NativeStackScreenProps<ReportStackParamList, 'ReportReview'>;
const REPORT_COUNTRY = 'lk';
const REPORT_REGION = 'western';
const REPORT_TIME_ZONE = 'Asia/Colombo';

type PreparationState =
  | { phase: 'preparing' }
  | { phase: 'ready'; demo: boolean }
  | {
    phase: 'error';
    messageKey: string;
    validationStatus?: 422;
    validationIssues?: readonly ApiValidationIssue[];
    validationCode?: string;
  };

function prepareErrorKey(error: unknown): string {
  if (!(error instanceof ApiError)) return 'review.prepareFailed';
  const code = error.reportError?.code;
  if (error.kind === 'network' || error.kind === 'timeout' || code === 'PREPARE_TIMEOUT' || code === 'PROCESSING_TIMEOUT') {
    return 'review.prepareConnection';
  }
  if (error.kind === 'rate-limit' || code === 'RATE_LIMITED') return 'review.prepareRateLimited';
  if (error.kind === 'validation' || (error.status !== undefined && error.status >= 400 && error.status < 500)) {
    return 'review.prepareValidation';
  }
  return 'review.prepareFailed';
}

function createErrorKey(error: unknown): string {
  if (!(error instanceof ApiError)) return 'review.submitUncertain';
  if (error.outcomeUncertain || error.kind === 'network' || error.kind === 'timeout'
    || error.kind === 'invalid-response' || error.kind === 'server' || (error.status ?? 0) >= 500) {
    return 'review.submitUncertain';
  }
  if (error.kind === 'rate-limit') return 'review.submitRateLimited';
  if (error.kind === 'validation') return 'review.submitValidation';
  if (error.kind === 'unauthorized' || error.kind === 'forbidden') return 'review.submitUnauthorized';
  return 'review.submitFailed';
}

function isUncertainCreateError(error: unknown): boolean {
  if (!(error instanceof ApiError)) return true;
  return error.outcomeUncertain || error.kind === 'network' || error.kind === 'timeout'
    || error.kind === 'invalid-response' || error.kind === 'server' || (error.status ?? 0) >= 500;
}

function buildPrepareRequest(draft: ReportingDraft, operationId: string): PrepareReportRequest {
  const location = draft.location?.kind === 'district'
    ? { kind: 'district' as const, district_id: draft.location.districtId }
    : draft.location?.kind === 'approximate'
      ? { kind: 'coordinates' as const, latitude: draft.location.latitude, longitude: draft.location.longitude }
      : undefined;
  return {
    country: REPORT_COUNTRY,
    region: REPORT_REGION,
    draft_id: draft.draftId,
    operation_id: operationId,
    source_revision: draft.sourceRevision,
    input_method: draft.inputMethod,
    confirmed_text: draft.confirmedText,
    ...(draft.inputMethod === 'voice' ? { transcription_id: draft.transcriptionId } : {}),
    ...(location ? { location } : {}),
  };
}

function buildCreateRequest(draft: ReportingDraft, preparationId: string): CreateReportRequest {
  if (!draft.subject || !draft.consentNoticeVersion || !draft.consentNoticeLocale || !draft.consentNotice) {
    throw new ApiError('validation', 'The report choices are incomplete.');
  }
  const context = reportContext(draft);
  return {
    country: REPORT_COUNTRY,
    region: REPORT_REGION,
    preparation_id: preparationId,
    source_revision: draft.sourceRevision,
    subject: draft.subject,
    time: {
      period: context.period ?? 'unknown',
      ...(draft.date ? { date: draft.date } : {}),
      ...(context.clock ? { clock_time: context.clock, timezone: REPORT_TIME_ZONE } : {}),
    },
    ...(context.lighting ? { street_lighting: context.lighting } : {}),
    consent_notice_version: draft.consentNoticeVersion,
    notice_locale: draft.consentNoticeLocale,
    identity_sharing: draft.consentChoice,
  };
}

function receiptSummary(
  receipt: ReportReceipt,
  draft: ReportingDraft,
  demo: boolean,
): ReportingReceiptSummary {
  if (!draft.consentNotice) throw new ApiError('validation', 'The consent notice is unavailable.');
  return {
    reportId: receipt.report_id,
    referenceCode: receipt.reference_code,
    receivedAt: receipt.received_at,
    status: receipt.status,
    consentChoice: receipt.consent.choice,
    consentNoticeVersion: receipt.consent.consent_notice_version,
    consentNoticeLocale: receipt.consent.notice_locale,
    consentNotice: draft.consentNotice,
    demo,
  };
}

function ReviewSection({ title, editLabel, onEdit, disabled, children }: {
  title: string;
  editLabel: string;
  onEdit: () => void;
  disabled?: boolean;
  children: string[];
}) {
  return (
    <Card mode="outlined" style={styles.card}>
      <Card.Content style={styles.cardContent}>
        <View style={styles.cardHeader}>
          <Text variant="titleMedium" style={styles.cardTitle} accessibilityRole="header">{title}</Text>
          <AppButton
            mode="text"
            compact
            disabled={disabled}
            accessibilityLabel={`${editLabel}: ${title}`}
            onPress={onEdit}
          >
            {editLabel}
          </AppButton>
        </View>
        {children.map((line, index) => (
          <Text key={`${index}-${line}`} variant="bodyLarge" style={styles.line}>{line}</Text>
        ))}
      </Card.Content>
    </Card>
  );
}

export function ReportReviewScreen({ navigation }: Props) {
  const { t } = useTranslation('reporting');
  const { t: tc } = useTranslation();
  const { user } = useAuth();
  const {
    draft,
    getCurrentDraft,
    updateDraft,
    setPreparedResult,
    beginCreateAttempt,
    markCreateOutcomeUncertain,
    markCreateOutcomeRuledOut,
    completeSuccessfulSubmit,
  } = useReportingDraft();
  const [preparation, setPreparation] = useState<PreparationState>({ phase: 'preparing' });
  const [submitErrorKey, setSubmitErrorKey] = useState<string | undefined>(undefined);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [expiryTick, setExpiryTick] = useState(0);
  const draftRef = useRef(draft);
  const ownerRef = useRef(user?.id);
  const prepareSequence = useRef(0);
  const prepareController = useRef<AbortController | undefined>(undefined);
  const submitLatch = useRef(false);
  const completed = useRef(false);

  useLayoutEffect(() => { draftRef.current = draft; }, [draft]);
  useLayoutEffect(() => { ownerRef.current = user?.id; }, [user?.id]);

  const prepare = useCallback(async () => {
    const snapshot = getCurrentDraft();
    const ownerId = user?.id;
    if (!ownerId || !snapshot || !snapshot.confirmedText.trim()) {
      setPreparation({ phase: 'error', messageKey: 'review.prepareValidation' });
      return;
    }
    if (snapshot.inputMethod === 'voice' && !snapshot.transcriptionId) {
      setPreparation({ phase: 'error', messageKey: 'review.voiceUnavailable' });
      return;
    }

    prepareController.current?.abort();
    const controller = new AbortController();
    prepareController.current = controller;
    const sequence = ++prepareSequence.current;
    const operationId = createDeviceUuid();
    setPreparation({ phase: 'preparing' });
    setSubmitErrorKey(undefined);
    updateDraft({ operationId });

    const request = buildPrepareRequest(snapshot, operationId);
    const isCurrentAttempt = () => (
      !controller.signal.aborted
      && sequence === prepareSequence.current
      && ownerRef.current === ownerId
      && draftRef.current.draftId === snapshot.draftId
      && draftRef.current.sourceRevision === snapshot.sourceRevision
    );

    try {
      const result = await services.reports.prepareReport(request, {
        userId: ownerId,
        signal: controller.signal,
      });
      if (!isCurrentAttempt()) return;
      setPreparedResult(result.data, undefined, result.mode === 'demo');
      setPreparation({ phase: 'ready', demo: result.mode === 'demo' });
    } catch (error) {
      if (!isCurrentAttempt()) return;
      const isValidationResponse = error instanceof ApiError && error.status === 422;
      const validationIssues = isValidationResponse ? error.validationIssues : undefined;
      const validationCode = isValidationResponse ? error.reportError?.code : undefined;
      setPreparation({
        phase: 'error',
        messageKey: prepareErrorKey(error),
        ...(isValidationResponse ? { validationStatus: 422 as const } : {}),
        ...(validationIssues?.length ? { validationIssues } : {}),
        ...(validationCode ? { validationCode } : {}),
      });
    }
  }, [getCurrentDraft, setPreparedResult, updateDraft, user?.id]);

  const cancelPreparation = useCallback(() => {
    prepareSequence.current += 1;
    prepareController.current?.abort();
    prepareController.current = undefined;
    navigation.goBack();
  }, [navigation]);

  useEffect(() => {
    const expiresAt = draft.preparedResult?.expiresAt;
    if (!expiresAt) return undefined;
    const expiry = Date.parse(expiresAt);
    const delay = Number.isFinite(expiry) ? Math.max(0, expiry - Date.now()) : 0;
    const timer = setTimeout(() => { setExpiryTick((tick) => tick + 1); }, delay + 1);
    return () => { clearTimeout(timer); };
  }, [draft.preparedResult?.expiresAt]);

  useFocusEffect(useCallback(() => {
    const currentDraft = draftRef.current;
    if (completed.current) return undefined;
    if (currentDraft.inputMethod === 'voice' && !currentDraft.transcriptionId) {
      setPreparation({ phase: 'error', messageKey: 'review.voiceUnavailable' });
      return undefined;
    }
    if (currentDraft.createAttemptStatus === 'pending') return undefined;
    if (currentDraft.createAttemptStatus === 'uncertain') {
      if (getUsablePreparedResult(currentDraft)) setPreparation({ phase: 'ready', demo: Boolean(currentDraft.preparedResult?.demo) });
      else void prepare();
      return () => {
        prepareSequence.current += 1;
        prepareController.current?.abort();
        prepareController.current = undefined;
      };
    }
    if (getUsablePreparedResult(currentDraft)) {
      setPreparation((current) => current.phase === 'ready'
        ? current
        : { phase: 'ready', demo: Boolean(currentDraft.preparedResult?.demo) });
      return undefined;
    }
    void prepare();
    return () => {
      prepareSequence.current += 1;
      prepareController.current?.abort();
      prepareController.current = undefined;
    };
  }, [
    draft.sourceRevision,
    draft.subject,
    draft.timePeriod,
    draft.date,
    draft.clockTime,
    draft.inputMethod,
    draft.consentChoice,
    draft.consentNoticeVersion,
    draft.consentNoticeLocale,
    draft.draftId,
    expiryTick,
    prepare,
    user?.id,
  ]));

  const prepared = getUsablePreparedResult(draft);
  const contextAnswers = reportContext(draft);
  const hasHiddenPersonalDetails = Boolean(prepared
    && /\[(?:PHONE|EMAIL|ID|PERSON|ADDRESS|PLATE|HANDLE)_[1-9][0-9]*\]/u.test(prepared.redactedText));
  const ready = preparation.phase === 'ready' && Boolean(prepared);
  const repetitionDetected = hasReportRepetition(draft.confirmedText)
    || Boolean(prepared && hasReportRepetition(prepared.redactedText));
  const showPreparing = preparation.phase === 'preparing' || (!prepared && preparation.phase !== 'error');
  const cannotSubmit = !ready || isSubmitting || !contextAnswers.complete || !draft.subject
    || !draft.consentNoticeVersion || !draft.consentNoticeLocale;
  const editDisabled = isSubmitting || draft.createAttemptStatus === 'uncertain' || draft.createAttemptStatus === 'pending';
  const submitAfterPrepare = useRef(false);
  const expiredRedactedText = useRef<string | undefined>(undefined);
  const [repetitionWarning, setRepetitionWarning] = useState<string | undefined>(undefined);
  const confirmedRepetition = useRef<string | undefined>(undefined);

  const repetitionContextKey = [user?.id, draft.draftId, draft.sourceRevision, prepared?.preparationId].join(':');

  const handleSubmit = async () => {
    if (submitLatch.current || isSubmitting) return;
    const snapshot = getCurrentDraft();
    if (!snapshot) {
      setSubmitErrorKey('review.submitUnauthorized');
      return;
    }
    const usablePrepared = getUsablePreparedResult(snapshot);
    if (!usablePrepared) {
      submitAfterPrepare.current = true;
      expiredRedactedText.current = snapshot.preparedResult?.redactedText;
      void prepare();
      return;
    }
    if (!snapshot.subject || !snapshot.consentNoticeVersion || !snapshot.consentNoticeLocale) {
      setSubmitErrorKey('review.submitValidation');
      return;
    }
    if (!reportContext(snapshot).complete) {
      setSubmitErrorKey('review.followUpRequired');
      return;
    }

    const ownerId = user?.id;
    if (!ownerId) {
      setSubmitErrorKey('review.submitUnauthorized');
      return;
    }

    let request: CreateReportRequest;
    try {
      request = buildCreateRequest(snapshot, usablePrepared.preparationId);
    } catch (error) {
      if (!(error instanceof ApiError)) throw error;
      setSubmitErrorKey('review.submitValidation');
      return;
    }

    const repetitionKey = [ownerId, snapshot.draftId, snapshot.sourceRevision, usablePrepared.preparationId].join(':');
    if ((hasReportRepetition(snapshot.confirmedText) || hasReportRepetition(usablePrepared.redactedText))
      && confirmedRepetition.current !== repetitionKey) {
      setRepetitionWarning(repetitionKey);
      return;
    }

    submitLatch.current = true;
    setIsSubmitting(true);
    setSubmitErrorKey(undefined);

    let idempotencyKey: string;
    try {
      idempotencyKey = beginCreateAttempt();
    } catch (error) {
      submitLatch.current = false;
      setIsSubmitting(false);
      if (!(error instanceof ReportDraftError)) throw error;
      if (error.code === 'draft_not_owned') setSubmitErrorKey('review.submitUnauthorized');
      else if (error.code === 'prepared_result_expired' || error.code === 'prepared_result_required') {
        submitAfterPrepare.current = true;
        expiredRedactedText.current = snapshot.preparedResult?.redactedText;
        void prepare();
      } else setSubmitErrorKey('review.submitValidation');
      return;
    }

    try {
      const result = await services.reports.createReport(request, idempotencyKey, { userId: ownerId });
      if (ownerRef.current !== ownerId || draftRef.current.draftId !== snapshot.draftId) return;

      completed.current = true;
      completeSuccessfulSubmit(idempotencyKey, receiptSummary(result.data, snapshot, result.mode === 'demo'));
      navigation.reset({
        index: 0,
        routes: [{
          name: 'ReportSubmitted',
          params: result.mode === 'demo' ? { demo: true } : undefined,
        }],
      });
    } catch (error) {
      if (ownerRef.current !== ownerId || draftRef.current.draftId !== snapshot.draftId) return;
      if (idempotencyKey) {
        if (isUncertainCreateError(error)) markCreateOutcomeUncertain(idempotencyKey);
        else markCreateOutcomeRuledOut(idempotencyKey);
      }
      setSubmitErrorKey(createErrorKey(error));
    } finally {
      submitLatch.current = false;
      setIsSubmitting(false);
    }
  };

  useEffect(() => {
    if (!submitAfterPrepare.current || preparation.phase !== 'ready' || !prepared) return;
    if (expiredRedactedText.current !== prepared.redactedText) {
      submitAfterPrepare.current = false;
      expiredRedactedText.current = undefined;
      return;
    }
    submitAfterPrepare.current = false;
    expiredRedactedText.current = undefined;
    void handleSubmit();
  }, [preparation, prepared]);

  const notProvided = t('review.notProvided');
  const who = draft.subject === 'me' ? t('who.me')
    : draft.subject === 'someone_else' ? t('who.someoneElse') : notProvided;
  const time = [
    contextAnswers.period ? t(`when.options.${contextAnswers.period}`) : notProvided,
    draft.date ? t('review.dateLine', { date: draft.date }) : undefined,
    contextAnswers.clock ? t('review.clockLine', { time: contextAnswers.clock }) : undefined,
  ].filter((line): line is string => Boolean(line));
  const where = draft.location?.kind === 'district'
    ? t('when.selectedDistrict', { district: t(`districts.${draft.location.districtId}`) })
    : draft.location?.kind === 'approximate' || draft.location?.kind === 'coarse_point'
      ? t('review.approximateArea')
      : t('review.notShared');
  const consentLabel = draft.consentNotice
    ? draft.consentChoice === 'anonymous'
      ? draft.consentNotice.option_anonymous_label
      : draft.consentNotice.option_share_label
    : notProvided;
  const consentMeaning = draft.consentNotice
    ? draft.consentChoice === 'anonymous'
      ? draft.consentNotice.option_anonymous_text
      : draft.consentNotice.option_share_text
    : t('review.consentUnavailable');

  return (
    <StepLayout
      step={{ current: 5, total: 5 }}
      title={t('review.title')}
      subtitle={t('review.subtitle')}
      footer={(
        <>
          <AppButton
            mode="outlined"
            style={styles.flex}
            disabled={isSubmitting}
            onPress={showPreparing ? cancelPreparation : () => { navigation.goBack(); }}
          >
            {showPreparing ? t('review.cancelPreparation') : tc('back')}
          </AppButton>
          <AppButton
            mode="contained"
            style={styles.flex}
            loading={isSubmitting}
            disabled={cannotSubmit}
            onPress={() => { void handleSubmit(); }}
          >
            {t('review.submit')}
          </AppButton>
        </>
      )}
    >
      {showPreparing ? (
        <View accessibilityLiveRegion="polite" style={styles.preparing}>
          <ActivityIndicator color={tokens.colors.navy} />
          <Text variant="bodyLarge" style={styles.statusText}>{t('review.preparing')}</Text>
        </View>
      ) : null}

      {preparation.phase === 'error' ? (
        <View style={styles.errorActions}>
          <InfoNote tone="error" icon="alert-circle-outline" text={t(preparation.messageKey)} />
          {preparation.validationStatus === 422 ? (
            <View style={styles.validationDiagnostics}>
              <Text variant="bodyMedium">
                {preparation.validationIssues?.length
                  ? t('review.validationDetails', {
                    details: preparation.validationIssues.map(({ field, type }) => `${field}: ${type}`).join(', '),
                  })
                  : preparation.validationCode
                    ? t('review.validationCode', { code: preparation.validationCode })
                    : t('review.validationRejected')}
              </Text>
            </View>
          ) : null}
          <AppButton mode="outlined" onPress={() => { void prepare(); }}>{t('review.prepareRetry')}</AppButton>
          <AppButton mode="text" onPress={() => { navigation.navigate('ReportDescribe'); }}>
            {t('review.editText')}
          </AppButton>
        </View>
      ) : null}

      {ready && prepared ? (
        <View style={styles.content}>
          {(preparation.demo || prepared.demo) ? <InfoNote icon="information-outline" text={t('review.demoOnly')} /> : null}

          <Card mode="outlined" style={styles.card}>
            <Card.Content style={styles.cardContent}>
              <Text variant="titleMedium" style={styles.cardTitle} accessibilityRole="header">
                {t(hasHiddenPersonalDetails ? 'review.redactedTitle' : 'review.textTitle')}
              </Text>
              <Text selectable variant="bodyLarge" style={styles.line}>{prepared.redactedText}</Text>
            </Card.Content>
          </Card>
          {repetitionDetected ? (
            <InfoNote tone="error" icon="alert-circle-outline" text={t('review.repetitionMessage')} />
          ) : null}
          <AppButton
            mode="outlined"
            disabled={editDisabled}
            onPress={() => { navigation.navigate('ReportDescribe'); }}
          >
            {t('review.editText')}
          </AppButton>

          {(contextAnswers.askTime || contextAnswers.askLighting) ? (
            <View style={styles.content}>
              <Text variant="titleMedium" accessibilityRole="header">{t('context.title')}</Text>
              {contextAnswers.askTime ? (
                <ChoiceGroup
                  label={t('context.timeQuestion')}
                  options={(['morning', 'afternoon', 'evening', 'night', 'late_night'] as const)
                    .map((value) => ({ value, label: t(`context.periods.${value}`) }))}
                  value={draft.followUpPeriod}
                  onChange={(followUpPeriod) => { updateDraft({ followUpPeriod }); }}
                />
              ) : null}
              {contextAnswers.askLighting ? (
                <ChoiceGroup
                  label={t('context.lightingQuestion')}
                  options={(['working', 'dim', 'off_or_broken', 'no_streetlights'] as const)
                    .map((value) => ({ value, label: t(`context.lighting.${value}`) }))}
                  value={draft.streetLighting}
                  onChange={(streetLighting) => { updateDraft({ streetLighting }); }}
                />
              ) : null}
            </View>
          ) : null}

          {prepared.translationStatus === 'translated' ? (
            <Card mode="outlined" style={styles.card}>
              <Card.Content style={styles.cardContent}>
                <Text variant="labelLarge" style={styles.translationLabel}>{t('review.machineTranslated')}</Text>
                <Text selectable variant="bodyLarge" style={styles.line}>{prepared.englishText}</Text>
              </Card.Content>
            </Card>
          ) : null}

          <ReviewSection
            title={t('review.who')}
            editLabel={tc('edit')}
            disabled={editDisabled}
            onEdit={() => { navigation.navigate('ReportWho'); }}
          >
            {[who]}
          </ReviewSection>
          <ReviewSection
            title={t('review.time')}
            editLabel={tc('edit')}
            disabled={editDisabled}
            onEdit={() => { navigation.navigate('ReportWhen'); }}
          >
            {time.length ? time : [notProvided]}
          </ReviewSection>
          <ReviewSection
            title={t('review.place')}
            editLabel={tc('edit')}
            disabled={editDisabled}
            onEdit={() => { navigation.navigate('ReportWhen'); }}
          >
            {[where]}
          </ReviewSection>
          <ReviewSection
            title={t('review.consent')}
            editLabel={tc('edit')}
            disabled={editDisabled}
            onEdit={() => { navigation.navigate('ReportConsent'); }}
          >
            {[consentLabel, consentMeaning]}
          </ReviewSection>
        </View>
      ) : null}

      {submitErrorKey ? (
        <InfoNote tone="error" icon="alert-circle-outline" text={t(submitErrorKey)} />
      ) : null}
      <Portal>
        <Dialog visible={Boolean(repetitionWarning && repetitionWarning === repetitionContextKey)}
          style={styles.repetitionDialog}
          onDismiss={() => { setRepetitionWarning(undefined); }}>
          <Dialog.Title style={styles.repetitionDialogTitle}>{t('review.repetitionTitle')}</Dialog.Title>
          <Dialog.Content>
            <Text style={styles.repetitionDialogText}>{t('review.repetitionMessage')}</Text>
          </Dialog.Content>
          <Dialog.Actions style={styles.repetitionDialogActions}>
            <AppButton mode="text" style={styles.repetitionDialogButton} onPress={() => {
              setRepetitionWarning(undefined);
              confirmedRepetition.current = undefined;
              navigation.navigate('ReportDescribe');
            }}>{t('review.repetitionEdit')}</AppButton>
            <AppButton mode="contained" style={styles.repetitionDialogButton} disabled={isSubmitting} onPress={() => {
              confirmedRepetition.current = repetitionWarning;
              setRepetitionWarning(undefined);
              void handleSubmit();
            }}>{t('review.repetitionSubmit')}</AppButton>
          </Dialog.Actions>
        </Dialog>
      </Portal>
    </StepLayout>
  );
}

const styles = StyleSheet.create({
  repetitionDialog: { borderRadius: tokens.radii.md },
  repetitionDialogTitle: { fontSize: 22, lineHeight: 28, flexShrink: 1 },
  repetitionDialogText: { color: tokens.colors.textPrimary, fontSize: 16, lineHeight: 24, flexShrink: 1 },
  repetitionDialogActions: { flexDirection: 'column', alignItems: 'stretch', gap: tokens.spacing.sm },
  repetitionDialogButton: { width: '100%', marginRight: 0 },
  flex: { flex: 1 },
  content: { gap: tokens.spacing.md },
  preparing: { flexDirection: 'row', alignItems: 'center', gap: tokens.spacing.md, paddingVertical: tokens.spacing.lg },
  statusText: { flex: 1, color: tokens.colors.textSecondary },
  errorActions: { gap: tokens.spacing.md },
  validationDiagnostics: { gap: tokens.spacing.xs, padding: tokens.spacing.sm, backgroundColor: tokens.colors.mintSoft },
  card: {
    borderColor: tokens.colors.border,
    backgroundColor: tokens.colors.surface,
    borderRadius: tokens.radii.lg,
    ...tokens.shadows.card,
  },
  cardContent: { gap: tokens.spacing.sm },
  cardHeader: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: tokens.spacing.sm },
  cardTitle: { color: tokens.colors.navy },
  line: { color: tokens.colors.textPrimary },
  translationLabel: { color: tokens.colors.textSecondary },
});
