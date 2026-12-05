import { useEffect, useState } from 'react';
import { useNavigation, useRoute } from '@react-navigation/native';
import { useTranslation } from 'react-i18next';
import { ActivityIndicator, Linking, Pressable, ScrollView, Text, View } from 'react-native';
import { tokens } from '../../../shared/theme/tokens';
import { AppButton } from '../../../shared/components/AppButton';
import { getReportGuidance } from '../../../services/api/reporting';
import type { ReportGuidanceResponse } from '../../../services/contracts/reporting';

type GuidanceState = 'loading' | 'ready' | 'pending' | 'unavailable' | 'lookup_failed' | 'error';

const PENDING_RETRY_MS = 3000;
const MAX_PENDING_ATTEMPTS = 10;

export function ReportGuidanceScreen() {
  const { t } = useTranslation('reporting');
  const route = useRoute<any>();
  const navigation = useNavigation<any>();
  const reportId = route.params?.reportId as string;
  const [state, setState] = useState<GuidanceState>('loading');
  const [data, setData] = useState<ReportGuidanceResponse | null>(null);
  const [retryNonce, setRetryNonce] = useState(0);

  const retryGuidance = () => {
    setData(null);
    setState('loading');
    setRetryNonce((x) => x + 1);
  };

  useEffect(() => {
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let attempt = 0;
    const controller = new AbortController();
    const fetchOnce = async () => {
      try {
        const result = await getReportGuidance(reportId, controller.signal);
        if (cancelled) return;
        switch (result.status) {
          case 'pending':
            if (attempt < MAX_PENDING_ATTEMPTS) {
              attempt += 1;
              setState('pending');
              timer = setTimeout(run, PENDING_RETRY_MS);
            } else {
              setState('error');
            }
            break;
          case 'ready':
          case 'unavailable':
          case 'lookup_failed':
            setData(result);
            setState(result.status);
            break;
        }
      } catch {
        if (!cancelled) setState('error');
      }
    };
    // fetchOnce catches its own errors; this also covers anything it might rethrow.
    const run = () => {
      fetchOnce().catch(() => {
        if (!cancelled) setState('error');
      });
    };
    run();
    return () => {
      cancelled = true;
      controller.abort();
      if (timer) clearTimeout(timer);
    };
  }, [reportId, retryNonce]);

  if (state === 'loading' || state === 'pending') {
    return (
      <View style={{ flex: 1, alignItems: 'center', justifyContent: 'center', backgroundColor: tokens.colors.screenBackground }}>
        <ActivityIndicator color={tokens.colors.navy} />
        <Text style={{ marginTop: tokens.spacing.md, color: tokens.colors.textSecondary }}>{t('guidance.loading', 'Analysing…')}</Text>
      </View>
    );
  }
  if (state === 'error') {
    return (
      <View style={{ flex: 1, alignItems: 'center', justifyContent: 'center', padding: tokens.spacing.lg, backgroundColor: tokens.colors.screenBackground }}>
        <Text style={{ color: tokens.colors.textPrimary, marginBottom: tokens.spacing.md }}>{t('guidance.tryAgain', 'Try again')}</Text>
        <AppButton mode="contained" onPress={retryGuidance}>{t('guidance.retry', 'Retry')}</AppButton>
      </View>
    );
  }
  if (state === 'unavailable') {
    const localizedNotice = data?.localized_notice ?? data?.notice?.[data.language];
    return (
      <View style={{ flex: 1, alignItems: 'center', justifyContent: 'center', padding: tokens.spacing.lg, backgroundColor: tokens.colors.screenBackground }}>
        <Text style={{ color: tokens.colors.textSecondary, textAlign: 'center' }}>{t('guidance.unavailable', 'No support resources or legal passages were found for this report.')}</Text>
        {localizedNotice ? <Text style={{ color: tokens.colors.textSecondary, textAlign: 'center', marginTop: tokens.spacing.md }}>{localizedNotice}</Text> : null}
        <AppButton mode="contained" onPress={() => navigation.goBack()} style={{ marginTop: tokens.spacing.md }}>{t('done', 'Done')}</AppButton>
      </View>
    );
  }
  const passages = data?.legal_passages ?? [];
  const resources = data?.resources ?? [];
  const localizedNotice = data?.localized_notice ?? data?.notice?.[data.language];
  const isEmptyReady = state === 'ready' && resources.length === 0 && passages.length === 0;
  return (
    <ScrollView style={{ flex: 1, backgroundColor: tokens.colors.screenBackground }} contentContainerStyle={{ padding: tokens.spacing.md }}>
      {state === 'lookup_failed' ? (
        <View style={{ marginBottom: tokens.spacing.md }}>
          <Text style={{ color: tokens.colors.textPrimary, marginBottom: tokens.spacing.md }}>{t('guidance.lookupFailed', "Couldn't load resources or legal information. Try again.")}</Text>
          <AppButton mode="contained" onPress={retryGuidance}>{t('guidance.retry', 'Retry')}</AppButton>
        </View>
      ) : null}
      {isEmptyReady ? (
        <Text style={{ color: tokens.colors.textSecondary, textAlign: 'center' }}>{t('guidance.empty', 'No support resources or legal passages were found for this report.')}</Text>
      ) : null}
      {resources.map((r) => {
        const phones = r.contact_details?.phones ?? [];
        const websites = r.contact_details?.websites ?? [];
        return (
          <View key={r.resource_id} style={{ backgroundColor: tokens.colors.surface, borderRadius: tokens.radii.md, padding: tokens.spacing.md, marginBottom: tokens.spacing.md, ...tokens.shadows.card }}>
            {r.display_name ? <Text style={{ fontWeight: '600', color: tokens.colors.textPrimary }}>{r.display_name}</Text> : null}
            {phones.map((phone: string) => (
              <Pressable key={phone} onPress={() => Linking.openURL(`tel:${phone}`)}>
                <Text style={{ color: tokens.colors.navy }}>{phone}</Text>
              </Pressable>
            ))}
            {websites.map((website: string) => (
              <Pressable key={website} onPress={() => Linking.openURL(website)}>
                <Text style={{ color: tokens.colors.navy }}>{website}</Text>
              </Pressable>
            ))}
            {r.hours ? <Text style={{ color: tokens.colors.textSecondary }}>{r.hours}</Text> : null}
          </View>
        );
      })}
      {passages.map((p) => (
        <View key={p.chunk_id} style={{ backgroundColor: tokens.colors.surface, borderRadius: tokens.radii.md, padding: tokens.spacing.md, marginBottom: tokens.spacing.md, ...tokens.shadows.card }}>
          {p.demo ? <Text style={{ color: tokens.colors.status.warning, fontWeight: '700', marginBottom: tokens.spacing.xs }}>DEMO - not real law</Text> : null}
          {p.passage ? <Text style={{ color: tokens.colors.textPrimary }}>{p.passage}</Text> : null}
          {p.citation ? <Text style={{ color: tokens.colors.textSecondary, marginTop: tokens.spacing.xs }}>{p.citation}</Text> : null}
        </View>
      ))}
      {localizedNotice ? <Text style={{ color: tokens.colors.textSecondary, marginTop: tokens.spacing.md }}>{localizedNotice}</Text> : null}
      <AppButton mode="contained" onPress={() => navigation.goBack()} style={{ marginTop: tokens.spacing.lg }}>{t('done', 'Done')}</AppButton>
    </ScrollView>
  );
}
