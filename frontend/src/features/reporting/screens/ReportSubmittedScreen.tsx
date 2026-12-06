import { type NavigationProp, useNavigation } from '@react-navigation/native';
import * as Clipboard from 'expo-clipboard';
import type { NativeStackScreenProps } from '@react-navigation/native-stack';
import { useLayoutEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Pressable, StyleSheet, View } from 'react-native';
import { Dialog, Icon, Portal, Text } from 'react-native-paper';

import type { ReportStackParamList, RootStackParamList } from '../../../app/navigation/navigation.types';
import { AppButton } from '../../../shared/components/AppButton';
import { InfoNote } from '../../../shared/components/InfoNote';
import { StepLayout } from '../../../shared/layouts/StepLayout';
import { tokens } from '../../../shared/theme/tokens';
import { ApiError } from '../../../services/api/ApiError';
import { services } from '../../../services';
import { tapDetailsRequestSchema, type TapDetailsRequest } from '../../../services/contracts/reporting';
import { useAuth } from '../../account/authContext';
import { useReportingDraft } from '../reportDraft';
import { createDeviceUuid, type DraftConsentChoice } from '../reportDraftState';

type Props = NativeStackScreenProps<ReportStackParamList, 'ReportSubmitted'>;
type TapField = keyof TapDetailsRequest;

const TAP_OPTIONS = {
  lighting: ['daylight', 'well_lit', 'dim', 'dark', 'unknown', 'prefer_not_to_say'],
  crowd: ['crowded', 'some_people', 'quiet', 'alone', 'unknown', 'prefer_not_to_say'],
  setting: ['street', 'public_transport', 'stop_or_station', 'workplace_or_education', 'indoor_public_place', 'other', 'unknown', 'prefer_not_to_say'],
  transport: ['walking', 'bus', 'train', 'three_wheeler', 'taxi_or_ride_hail', 'private_vehicle', 'none', 'other', 'unknown', 'prefer_not_to_say'],
} as const satisfies Record<TapField, readonly string[]>;

type ActionKind = 'consent' | 'withdraw' | 'delete' | 'tap';
type TapAnswers = Partial<Record<TapField, string>>;
type ActionResult = { mode: 'api' | 'demo' };
type PendingAction = {
  kind: ActionKind;
  key: string;
  failureKey: string;
  run: () => Promise<ActionResult>;
  onSuccess: (result: ActionResult) => void;
};
type ConfirmationDialog =
  | { kind: 'consent'; choice: DraftConsentChoice }
  | { kind: 'withdraw' }
  | { kind: 'delete' }
  | { kind: 'deleted' };

const TAP_FIELDS: readonly TapField[] = ['crowd', 'setting', 'transport'];

function isUncertain(error: unknown): boolean {
  return error instanceof ApiError
    && (error.outcomeUncertain || error.kind === 'network' || error.kind === 'timeout');
}

export function ReportSubmittedScreen({ navigation, route }: Props) {
  const { t, i18n } = useTranslation('reporting');
  const { t: tc } = useTranslation();
  const { user } = useAuth();
  const { reportingReceipt, startOver, updateReportingReceipt } = useReportingDraft();
  const rootNavigation = useNavigation<NavigationProp<RootStackParamList>>();
  const [dialog, setDialog] = useState<ConfirmationDialog>();
  const [busyAction, setBusyAction] = useState<ActionKind>();
  const [actionErrorKey, setActionErrorKey] = useState<string>();
  const [canRetry, setCanRetry] = useState(false);
  const [actionMessageKey, setActionMessageKey] = useState<string>();
  const [actionDemo, setActionDemo] = useState(false);
  const [copyMessageKey, setCopyMessageKey] = useState<string>();
  const [tapOpen, setTapOpen] = useState(false);
  const [tapSubmitted, setTapSubmitted] = useState(false);
  const [tapAnswers, setTapAnswers] = useState<TapAnswers>({});
  const [openMenu, setOpenMenu] = useState<TapField>();
  const actionLatch = useRef(false);
  const pendingAction = useRef<PendingAction | undefined>(undefined);
  const ownerRef = useRef(user?.id);
  const receiptRef = useRef(reportingReceipt);

  useLayoutEffect(() => { ownerRef.current = user?.id; }, [user?.id]);
  useLayoutEffect(() => { receiptRef.current = reportingReceipt; }, [reportingReceipt]);

  const finish = (destination: 'Home' | 'SafetyMap') => {
    startOver();
    navigation.reset({ index: 0, routes: [{ name: 'ReportDescribe' }] });
    rootNavigation.navigate('MainTabs', { screen: destination });
  };

  const isCurrentReceipt = (ownerId: string, reportId: string) => (
    ownerRef.current === ownerId && receiptRef.current?.reportId === reportId
  );

  const performAction = async (action: PendingAction) => {
    if (actionLatch.current) return;
    actionLatch.current = true;
    setBusyAction(action.kind);
    setActionErrorKey(undefined);
    setCanRetry(false);
    setActionMessageKey(undefined);

    try {
      const result = await action.run();
      pendingAction.current = undefined;
      action.onSuccess(result);
      if (result.mode === 'demo') setActionDemo(true);
    } catch (error) {
      if (action.kind === 'delete' && error instanceof ApiError && error.kind === 'not-found') {
        pendingAction.current = undefined;
        action.onSuccess({ mode: 'api' });
        return;
      }
      const uncertain = isUncertain(error);
      setActionErrorKey(uncertain ? 'submitted.actionUncertain' : action.failureKey);
      setCanRetry(uncertain);
      if (!uncertain) pendingAction.current = undefined;
    } finally {
      actionLatch.current = false;
      setBusyAction(undefined);
    }
  };

  const beginAction = (action: Omit<PendingAction, 'key'>) => {
    if (actionLatch.current || canRetry) return;
    const pending = { ...action, key: createDeviceUuid() };
    pendingAction.current = pending;
    void performAction(pending);
  };

  const retryAction = () => {
    if (canRetry && pendingAction.current) void performAction(pendingAction.current);
  };

  const changeConsent = (choice: DraftConsentChoice) => {
    const receipt = receiptRef.current;
    const ownerId = user?.id;
    if (!receipt || !ownerId) return;
    beginAction({
      kind: 'consent',
      failureKey: 'submitted.consentFailed',
      run: () => services.reports.updateConsent(
        receipt.reportId,
        {
          share_identity: choice === 'share_identity',
          notice_version: receipt.consentNoticeVersion,
          notice_locale: receipt.consentNoticeLocale,
        },
        pendingAction.current?.key ?? '',
        { userId: ownerId },
      ),
      onSuccess: (result) => {
        if (!isCurrentReceipt(ownerId, receipt.reportId)) return;
        updateReportingReceipt({
          consentChoice: choice,
          demo: receipt.demo || result.mode === 'demo',
        });
        setActionMessageKey('submitted.consentUpdated');
      },
    });
  };

  const withdraw = () => {
    const receipt = receiptRef.current;
    const ownerId = user?.id;
    if (!receipt || !ownerId) return;
    beginAction({
      kind: 'withdraw',
      failureKey: 'submitted.withdrawFailed',
      run: () => services.reports.withdrawReport(
        receipt.reportId,
        pendingAction.current?.key ?? '',
        { userId: ownerId },
      ),
      onSuccess: (result) => {
        if (!isCurrentReceipt(ownerId, receipt.reportId)) return;
        updateReportingReceipt({ status: 'withdrawn', demo: receipt.demo || result.mode === 'demo' });
        setActionMessageKey('submitted.withdrawSuccess');
      },
    });
  };

  const deleteReport = () => {
    const receipt = receiptRef.current;
    const ownerId = user?.id;
    if (!receipt || !ownerId) return;
    beginAction({
      kind: 'delete',
      failureKey: 'submitted.deleteFailed',
      run: () => services.reports.deleteReport(
        receipt.reportId,
        pendingAction.current?.key ?? '',
        { userId: ownerId },
      ),
      onSuccess: (result) => {
        if (!isCurrentReceipt(ownerId, receipt.reportId)) return;
        startOver();
        setActionDemo(result.mode === 'demo');
        setDialog({ kind: 'deleted' });
      },
    });
  };

  const sendTapDetails = () => {
    const receipt = receiptRef.current;
    const ownerId = user?.id;
    if (!receipt || !ownerId) return;
    const request = tapDetailsRequestSchema.parse(tapAnswers);
    if (!Object.keys(request).length) return;
    beginAction({
      kind: 'tap',
      failureKey: 'submitted.tapFailed',
      run: () => services.reports.addTapDetails(
        receipt.reportId,
        request,
        pendingAction.current?.key ?? '',
        { userId: ownerId },
      ),
      onSuccess: (result) => {
        if (!isCurrentReceipt(ownerId, receipt.reportId)) return;
        setTapSubmitted(true);
        setTapOpen(false);
        updateReportingReceipt({ demo: receipt.demo || result.mode === 'demo' });
        setActionMessageKey('submitted.tapThanks');
      },
    });
  };

  const copyReference = async () => {
    const receipt = receiptRef.current;
    if (!receipt) return;
    try {
      await Clipboard.setStringAsync(receipt.referenceCode);
      setCopyMessageKey('submitted.copied');
    } catch {
      setCopyMessageKey('submitted.copyFailed');
    }
  };

  const confirmDialog = () => {
    if (dialog?.kind === 'consent') changeConsent(dialog.choice);
    else if (dialog?.kind === 'withdraw') withdraw();
    else if (dialog?.kind === 'delete') deleteReport();
    setDialog(undefined);
  };

  const receipt = reportingReceipt;
  const consentNotice = receipt?.consentNotice;
  const isWithdrawn = receipt?.status === 'withdrawn';
  const hasTapAnswer = TAP_FIELDS.some((field) => tapAnswers[field] !== undefined);
  const currentConsentText = receipt && consentNotice
    ? receipt.consentChoice === 'anonymous'
      ? consentNotice.option_anonymous_text
      : consentNotice.option_share_text
    : undefined;
  const currentConsentLabel = receipt && consentNotice
    ? receipt.consentChoice === 'anonymous'
      ? consentNotice.option_anonymous_label
      : consentNotice.option_share_label
    : undefined;
  const receivedTime = receipt
    ? new Date(receipt.receivedAt).toLocaleString(i18n.resolvedLanguage ?? i18n.language)
    : '';
  const isDemo = Boolean(receipt?.demo || route.params?.demo || actionDemo);
  const controlsDisabled = Boolean(busyAction || canRetry);

  return (
    <StepLayout
      title={t('submitted.receivedTitle')}
      subtitle={t('submitted.subtitle')}
      footer={(
        <View style={styles.footerButtons}>
          {receipt ? (
            <AppButton
              mode="contained"
              style={styles.footerButton}
              onPress={() => {
                navigation.navigate('ReportGuidance', { reportId: receipt.reportId });
              }}
            >
              {t('submitted.seeWhatNext', 'Support Options')}
            </AppButton>
          ) : null}
          <AppButton
            mode="contained"
            style={styles.footerButton}
            onPress={() => { finish('Home'); }}
          >
            {tc('done')}
          </AppButton>
        </View>
      )}
    >
      {receipt ? (
        <View style={styles.content}>
          {isDemo ? <InfoNote icon="information-outline" text={t('submitted.demoOnly')} /> : null}
          <Icon source="check-circle-outline" size={48} color={tokens.colors.status.success} />
          <Text selectable variant="bodyLarge" style={styles.reference}>
            {t('submitted.referenceCode', { code: receipt.referenceCode })}
          </Text>
          <AppButton
            mode="outlined"
            icon="content-copy"
            accessibilityLabel={t('submitted.copyReference')}
            onPress={() => { void copyReference(); }}
          >
            {t('submitted.copyReference')}
          </AppButton>
          {copyMessageKey ? (
            <Text accessibilityLiveRegion="polite" style={styles.feedback}>{t(copyMessageKey)}</Text>
          ) : null}
          <Text variant="titleMedium" style={styles.received}>{t(`submitted.${receipt.status}`)}</Text>
          <Text variant="bodyMedium" style={styles.secondary}>
            {t('submitted.receivedAt', { time: receivedTime })}
          </Text>

          {receipt.consentChoice === 'anonymous' && consentNotice ? (
            <InfoNote icon="shield-check-outline" text={consentNotice.option_anonymous_text} />
          ) : null}

          <AppButton mode="outlined" icon="alarm-light-outline"
            onPress={() => { rootNavigation.navigate('Sos'); }}>
            {t('submitted.openSos')}
          </AppButton>

          {!isWithdrawn ? (
            <AppButton mode="outlined" icon="comment-question-outline"
              onPress={() => { rootNavigation.navigate('ReportFollowups', { reportId: receipt.reportId }); }}>
              {t('submitted.followups')}
            </AppButton>
          ) : null}

          <View style={styles.section}>
            <Text variant="titleMedium" style={styles.sectionTitle}>{t('submitted.identitySharing')}</Text>
            {currentConsentLabel ? <Text variant="bodyLarge">{currentConsentLabel}</Text> : null}
            {currentConsentText ? <Text variant="bodyMedium" style={styles.secondary}>{currentConsentText}</Text> : null}
            <AppButton
              mode="outlined"
              disabled={controlsDisabled || isWithdrawn || !consentNotice}
              loading={busyAction === 'consent'}
              onPress={() => {
                setDialog({
                  kind: 'consent',
                  choice: receipt.consentChoice === 'anonymous' ? 'share_identity' : 'anonymous',
                });
              }}
            >
              {t('submitted.changeIdentity')}
            </AppButton>
          </View>

          <View style={styles.section}>
            <Text variant="titleMedium" style={styles.sectionTitle}>{t('submitted.manageReport')}</Text>
            <AppButton
              mode="outlined"
              disabled={controlsDisabled || isWithdrawn}
              loading={busyAction === 'withdraw'}
              onPress={() => { setDialog({ kind: 'withdraw' }); }}
            >
              {t('submitted.withdraw')}
            </AppButton>
            <AppButton
              mode="outlined"
              disabled={controlsDisabled}
              loading={busyAction === 'delete'}
              onPress={() => { setDialog({ kind: 'delete' }); }}
            >
              {t('submitted.delete')}
            </AppButton>
          </View>

          <View style={styles.section}>
            <Text variant="titleMedium" style={styles.sectionTitle}>{t('submitted.tapTitle')}</Text>
            {!tapSubmitted ? (
              <>
                <Text variant="bodyMedium" style={styles.secondary}>{t('submitted.tapIntro')}</Text>
                {!tapOpen ? (
                  <AppButton mode="outlined" disabled={controlsDisabled} onPress={() => { setTapOpen(true); }}>
                    {t('submitted.addTapDetails')}
                  </AppButton>
                ) : (
                  <View style={styles.tapForm}>
                    {TAP_FIELDS.map((field) => (
                      <View key={field} style={styles.tapQuestion}>
                        <Text variant="titleSmall">{t(`submitted.tapQuestions.${field}`)}</Text>
                        <Pressable
                          accessibilityRole="button"
                          accessibilityState={{ expanded: openMenu === field, disabled: controlsDisabled }}
                          disabled={controlsDisabled}
                          onPress={() => { setOpenMenu(openMenu === field ? undefined : field); }}
                          style={styles.tapAnswer}
                        >
                          <Text variant="bodyLarge">
                            {tapAnswers[field]
                              ? t(`submitted.tapOptions.${field}.${tapAnswers[field]}`)
                              : t('submitted.chooseAnswer')}
                          </Text>
                        </Pressable>
                        {openMenu === field ? (
                          <View accessibilityRole="radiogroup" style={styles.tapOptions}>
                            {TAP_OPTIONS[field].map((option) => (
                              <Pressable
                              key={option}
                              accessibilityRole="radio"
                              accessibilityLabel={t(`submitted.tapOptions.${field}.${option}`)}
                              accessibilityState={{ checked: tapAnswers[field] === option }}
                              onPress={() => {
                                setTapAnswers((current) => ({ ...current, [field]: option }));
                                setOpenMenu(undefined);
                              }}
                              style={styles.tapOption}
                              >
                              <Text variant="bodyMedium">{t(`submitted.tapOptions.${field}.${option}`)}</Text>
                              </Pressable>
                            ))}
                          </View>
                        ) : null}
                      </View>
                    ))}
                    <AppButton
                      mode="contained"
                      disabled={controlsDisabled || !hasTapAnswer}
                      loading={busyAction === 'tap'}
                      onPress={sendTapDetails}
                    >
                      {t('submitted.sendTapDetails')}
                    </AppButton>
                    <AppButton mode="text" disabled={Boolean(busyAction)} onPress={() => { setTapOpen(false); }}>
                      {tc('cancel')}
                    </AppButton>
                  </View>
                )}
              </>
            ) : null}
          </View>

          {actionErrorKey ? (
            <Text accessibilityRole="alert" style={styles.error}>{t(actionErrorKey)}</Text>
          ) : null}
          {canRetry ? (
            <AppButton mode="outlined" disabled={Boolean(busyAction)} onPress={retryAction}>
              {t('submitted.retry')}
            </AppButton>
          ) : null}
          {actionMessageKey ? (
            <Text accessibilityLiveRegion="polite" style={styles.feedback}>{t(actionMessageKey)}</Text>
          ) : null}
        </View>
      ) : (
        <Text variant="bodyLarge">{t('submitted.empty')}</Text>
      )}
      <Portal>
        <Dialog visible={Boolean(dialog)} style={styles.dialog} onDismiss={() => { setDialog(undefined); }}>
          <Dialog.Title style={styles.dialogTitle}>
            {dialog?.kind === 'consent' ? t('submitted.confirmConsent')
              : dialog?.kind === 'withdraw' ? t('submitted.confirmWithdraw')
                : dialog?.kind === 'delete' ? t('submitted.confirmDelete')
                  : t('submitted.deleteSuccessTitle')}
          </Dialog.Title>
          <Dialog.Content>
            {dialog?.kind === 'deleted' && actionDemo ? (
              <Text variant="bodyMedium" style={styles.feedback}>{t('submitted.demoAction')}</Text>
            ) : null}
            <Text variant="bodyLarge" style={styles.dialogText}>
              {dialog?.kind === 'consent' && consentNotice
                ? dialog.choice === 'anonymous'
                  ? consentNotice.option_anonymous_text
                  : consentNotice.option_share_text
                : dialog?.kind === 'withdraw' ? t('submitted.withdrawExplanation')
                  : dialog?.kind === 'delete' ? t('submitted.deleteExplanation')
                    : dialog?.kind === 'deleted' ? t('submitted.deleteSuccess')
                      : ''}
            </Text>
          </Dialog.Content>
          <Dialog.Actions style={styles.dialogActions}>
            {/* Direct children only: Dialog.Actions adds props such as `compact` to each child, which a
                Fragment cannot take. */}
            {dialog?.kind === 'deleted' ? (
              <AppButton mode="contained" style={styles.dialogButton} onPress={() => { finish('Home'); }}>{tc('done')}</AppButton>
            ) : null}
            {dialog && dialog.kind !== 'deleted' ? (
              <AppButton mode="contained" style={styles.dialogButton} disabled={Boolean(busyAction)} onPress={confirmDialog}>
                {t('submitted.confirmAction')}
              </AppButton>
            ) : null}
            {dialog && dialog.kind !== 'deleted' ? (
              <AppButton mode="text" style={styles.dialogButton} onPress={() => { setDialog(undefined); }}>{tc('cancel')}</AppButton>
            ) : null}
          </Dialog.Actions>
        </Dialog>
      </Portal>
    </StepLayout>
  );
}

const styles = StyleSheet.create({
  // The confirmation popup: a card with square-ish corners and full-width stacked buttons,
  // like the repetition warning on the review screen, not Paper's default pill-shaped dialog.
  dialog: { borderRadius: tokens.radii.md, backgroundColor: tokens.colors.surface },
  dialogTitle: { fontSize: 22, lineHeight: 28, flexShrink: 1, color: tokens.colors.textPrimary },
  dialogText: { color: tokens.colors.textPrimary, lineHeight: 24, flexShrink: 1 },
  dialogActions: { flexDirection: 'column', alignItems: 'stretch', gap: tokens.spacing.sm },
  dialogButton: { width: '100%', marginLeft: 0, marginRight: 0 },
  content: { gap: tokens.spacing.md },
  footerButtons: {
    flexDirection: 'row',
    gap: tokens.spacing.sm,
    width: '100%',
  },
  footerButton: {
    flex: 1,
    minWidth: 0,
  },
  reference: { color: tokens.colors.navy, fontWeight: '700' },
  received: { color: tokens.colors.textPrimary },
  secondary: { color: tokens.colors.textSecondary },
  section: {
    gap: tokens.spacing.sm,
    padding: tokens.spacing.md,
    borderRadius: tokens.radii.md,
    backgroundColor: tokens.colors.surface,
    borderWidth: 1,
    borderColor: tokens.colors.border,
  },
  sectionTitle: { color: tokens.colors.navy },
  tapForm: { gap: tokens.spacing.md },
  tapQuestion: { gap: tokens.spacing.xs },
  tapAnswer: {
    minHeight: tokens.touchTarget,
    justifyContent: 'center',
    paddingHorizontal: tokens.spacing.md,
    borderRadius: tokens.radii.sm,
    borderWidth: 1,
    borderColor: tokens.colors.border,
    backgroundColor: tokens.colors.surface,
  },
  tapOptions: {
    gap: tokens.spacing.xs,
    padding: tokens.spacing.sm,
    borderRadius: tokens.radii.sm,
    backgroundColor: tokens.colors.surface,
  },
  tapOption: {
    minHeight: tokens.touchTarget,
    justifyContent: 'center',
    paddingHorizontal: tokens.spacing.md,
    borderRadius: tokens.radii.sm,
  },
  error: { color: tokens.colors.status.error },
  feedback: { color: tokens.colors.status.success },
});
