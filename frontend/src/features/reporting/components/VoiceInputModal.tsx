import { useCallback, useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { ActivityIndicator, Modal, Pressable, StyleSheet, View } from 'react-native';
import { Icon, Text } from 'react-native-paper';
import { SafeAreaView } from 'react-native-safe-area-context';

import { AppButton } from '../../../shared/components/AppButton';
import { ChoiceGroup } from '../../../shared/components/ChoiceGroup';
import { InfoNote } from '../../../shared/components/InfoNote';
import { tokens } from '../../../shared/theme/tokens';
import { ApiError } from '../../../services/api/ApiError';
import { TRANSCRIPTION_MAX_SECONDS, type VoiceLanguage } from '../../../services/contracts/reporting';
import { useTranscribeVoice } from '../hooks/useSubmitReport';
import { useVoiceCapture, wipeAudio, type CaptureStopReason } from '../hooks/useVoiceCapture';

type Phase = 'idle' | 'starting' | 'recording' | 'transcribing' | 'error';

export interface VoiceTranscriptResult {
  text: string;
  transcriptionId: string;
  // At least one part was unclear to the speech model; ask the reporter to check it.
  needsReview: boolean;
}

interface VoiceInputModalProps {
  visible: boolean;
  onClose: () => void;
  // The transcript goes into the editable description field; the reporter must review it.
  onTranscript: (result: VoiceTranscriptResult) => void;
}

const VOICE_LANGUAGES: readonly VoiceLanguage[] = ['si', 'ta', 'en'];

function defaultLanguage(interfaceLanguage: string | undefined): VoiceLanguage {
  const base = interfaceLanguage?.split('-')[0];
  return base === 'si' || base === 'ta' ? base : 'en';
}

function formatTime(totalSeconds: number) {
  const minutes = Math.floor(totalSeconds / 60);
  const seconds = totalSeconds % 60;
  return `${minutes}:${seconds.toString().padStart(2, '0')}`;
}

function errorKey(error: unknown): string {
  if (!(error instanceof ApiError)) return 'voice.error';
  const code = error.reportError?.code;
  if (code === 'NO_SPEECH') return 'voice.noSpeech';
  if (code === 'AUDIO_TOO_LONG' || code === 'AUDIO_TOO_LARGE' || error.kind === 'payload-too-large') return 'voice.tooLong';
  if (code === 'TRANSCRIPTION_RATE_LIMITED' || error.kind === 'rate-limit') return 'voice.rateLimited';
  if (code === 'PROCESSING_UNAVAILABLE' || error.kind === 'not-implemented' || error.kind === 'configuration') {
    return 'voice.unavailable';
  }
  return 'voice.error';
}

export function VoiceInputModal({ visible, onClose, onTranscript }: VoiceInputModalProps) {
  return (
    <Modal visible={visible} transparent animationType="slide" onRequestClose={onClose}>
      {/* Mounted only while open, so every opening starts from a clean state and closing wipes audio. */}
      {visible ? <VoiceSheet onClose={onClose} onTranscript={onTranscript} /> : null}
    </Modal>
  );
}

function VoiceSheet({ onClose, onTranscript }: Omit<VoiceInputModalProps, 'visible'>) {
  const { t, i18n } = useTranslation('reporting');
  const { t: tc } = useTranslation();
  const transcribe = useTranscribeVoice();
  const [language, setLanguage] = useState<VoiceLanguage>(() => defaultLanguage(i18n.resolvedLanguage ?? i18n.language));
  const [phase, setPhase] = useState<Phase>('idle');
  const [messageKey, setMessageKey] = useState<string>();
  const mounted = useRef(true);
  const finishing = useRef(false);
  const autoStop = useRef<(reason: CaptureStopReason) => void>(() => undefined);

  const capture = useVoiceCapture((reason) => { autoStop.current(reason); });

  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; };
  }, []);

  const fail = useCallback((key: string) => {
    if (!mounted.current) return;
    setMessageKey(key);
    setPhase('error');
  }, []);

  const finish = useCallback(async () => {
    if (finishing.current) return;
    finishing.current = true;
    const audio = capture.stop();
    try {
      if (!audio) {
        fail('voice.error');
        return;
      }
      setPhase('transcribing');
      const result = await transcribe.mutateAsync({ ...audio, voiceLanguage: language });
      if (!mounted.current) return;
      onTranscript({
        text: result.data.transcript,
        transcriptionId: result.data.transcription_id,
        needsReview: result.data.segments.some((segment) => segment.needs_review),
      });
    } catch (error) {
      fail(errorKey(error));
    } finally {
      // Uploaded once, then gone: the recording is never kept or retried.
      wipeAudio(audio);
      finishing.current = false;
    }
  }, [capture, fail, language, onTranscript, transcribe]);

  useEffect(() => {
    autoStop.current = (reason) => {
      if (reason === 'limit') void finish();
      else fail('voice.interrupted');
    };
  }, [fail, finish]);

  const begin = async () => {
    setMessageKey(undefined);
    setPhase('starting');
    const status = await capture.start();
    if (!mounted.current) return;
    if (status === 'recording') setPhase('recording');
    else fail(status === 'denied' ? 'voice.denied' : 'voice.error');
  };

  const cancel = () => {
    capture.discard();
    onClose();
  };

  const busy = phase === 'starting' || phase === 'recording' || phase === 'transcribing';
  const status = phase === 'recording' ? t('voice.recording', { time: formatTime(capture.seconds) })
    : phase === 'transcribing' ? t('voice.transcribing')
      : phase === 'error' ? t(messageKey ?? 'voice.error', { max: TRANSCRIPTION_MAX_SECONDS })
        : t('voice.idle');

  return (
    <View style={styles.backdrop}>
      <Pressable style={styles.scrim} onPress={cancel} accessibilityLabel={tc('close')} accessibilityRole="button" />
      <SafeAreaView style={styles.sheet} edges={['bottom']}>
        <Text variant="titleLarge" style={styles.title} accessibilityRole="header">{t('voice.title')}</Text>
        <InfoNote text={t('voice.privacyNote')} />
        {busy ? null : (
          <ChoiceGroup<VoiceLanguage>
            label={t('voice.languageLabel')}
            options={VOICE_LANGUAGES.map((value) => ({ value, label: t(`voice.languages.${value}`) }))}
            value={language}
            onChange={(value) => { if (value) setLanguage(value); }}
          />
        )}
        <View style={styles.status}>
          {phase === 'transcribing' || phase === 'starting'
            ? <ActivityIndicator size="large" color={tokens.colors.navy} />
            : <Icon source={phase === 'recording' ? 'microphone' : 'microphone-outline'} size={56} color={tokens.colors.navy} />}
          <Text variant="bodyLarge" style={styles.statusText} accessibilityLiveRegion="polite">{status}</Text>
          {phase === 'recording' ? (
            <Text variant="bodySmall" style={styles.limit}>{t('voice.limit', { max: TRANSCRIPTION_MAX_SECONDS })}</Text>
          ) : null}
        </View>
        {phase === 'idle' ? (
          <AppButton mode="contained" icon="microphone" onPress={() => { void begin(); }}>{t('voice.start')}</AppButton>
        ) : null}
        {phase === 'recording' ? (
          <AppButton mode="contained" icon="stop" onPress={() => { void finish(); }}>{t('voice.stop')}</AppButton>
        ) : null}
        {phase === 'error' ? (
          <AppButton mode="contained" icon="refresh" onPress={() => { setPhase('idle'); }}>{t('voice.retry')}</AppButton>
        ) : null}
        <AppButton mode="text" onPress={cancel}>{phase === 'error' ? t('voice.typeInstead') : tc('cancel')}</AppButton>
      </SafeAreaView>
    </View>
  );
}

const styles = StyleSheet.create({
  backdrop: { flex: 1, justifyContent: 'flex-end' },
  scrim: { position: 'absolute', top: 0, right: 0, bottom: 0, left: 0, backgroundColor: `${tokens.colors.textPrimary}99` },
  sheet: {
    gap: tokens.spacing.md,
    padding: tokens.spacing.lg,
    borderTopLeftRadius: tokens.radii.lg,
    borderTopRightRadius: tokens.radii.lg,
    backgroundColor: tokens.colors.surface,
  },
  title: { color: tokens.colors.navy },
  status: { alignItems: 'center', gap: tokens.spacing.sm, paddingVertical: tokens.spacing.md },
  statusText: { color: tokens.colors.textPrimary, textAlign: 'center' },
  limit: { color: tokens.colors.textSecondary },
});
