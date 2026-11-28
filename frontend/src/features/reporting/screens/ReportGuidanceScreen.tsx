import { useEffect, useState } from 'react';
import { useNavigation, useRoute } from '@react-navigation/native';
import { useTranslation } from 'react-i18next';
import { ActivityIndicator, Linking, Pressable, ScrollView, Text, View } from 'react-native';
import { tokens } from '../../../shared/theme/tokens';
import { AppButton } from '../../../shared/components/AppButton';

type GuidanceState = 'loading' | 'ready' | 'pending' | 'unavailable' | 'error';

const PENDING_RETRY_MS = 3000;
const MAX_PENDING_ATTEMPTS = 10;

export function ReportGuidanceScreen() {
  const { t } = useTranslation('reporting');
  const route = useRoute<any>();
  const navigation = useNavigation<any>();
  const reportId = route.params?.reportId as string;
  const [state, setState] = useState<GuidanceState>('loading');
  const [data, setData] = useState<any>(null);
  const [retryNonce, setRetryNonce] = useState(0);

  useEffect(() => {
    let cancelled = false;
    let timer: any;
    let attempt = 0;
    const fetchOnce = async () => {
      try {
        const res = await fetch(`/reports/${reportId}/guidance`);
        if (!res.ok) throw new Error('fetch_failed');
        const json = await res.json();
        if (cancelled) return;
        if (json?.status === 'pending') {
          if (attempt < MAX_PENDING_ATTEMPTS) {
            attempt += 1;
            setState('pending');
            timer = setTimeout(fetchOnce, PENDING_RETRY_MS);
          } else {
            setState('error');
          }
        } else if (json?.status === 'ready') {
          setData(json);
          setState('ready');
        } else if (json?.status === 'unavailable') {
          setData(json);
          setState('unavailable');
        } else {
          setState('error');
        }
      } catch (e) {
        if (!cancelled) setState('error');
      }
    };
    setState('loading');
    fetchOnce();
    return () => { cancelled = true; if (timer) clearTimeout(timer); };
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
        <AppButton mode="contained" onPress={() => setRetryNonce((x) => x + 1)}>{t('guidance.retry', 'Retry')}</AppButton>
      </View>
    );
  }
  if (state === 'unavailable') {
    return (
      <View style={{ flex: 1, alignItems: 'center', justifyContent: 'center', padding: tokens.spacing.lg, backgroundColor: tokens.colors.screenBackground }}>
        <Text style={{ color: tokens.colors.textSecondary, textAlign: 'center' }}>{t('guidance.unavailable', 'No additional support or legal information is available for this report.')}</Text>
        <AppButton mode="contained" onPress={() => navigation.goBack()} style={{ marginTop: tokens.spacing.md }}>{t('done', 'Done')}</AppButton>
      </View>
    );
  }
  const passages = Array.isArray(data?.legal_passages) ? data.legal_passages : [];
  const resources = Array.isArray(data?.resources) ? data.resources : [];
  return (
    <ScrollView style={{ flex: 1, backgroundColor: tokens.colors.screenBackground }} contentContainerStyle={{ padding: tokens.spacing.md }}>
      {resources.map((r: any, i: number) => {
        const phones = Array.isArray(r?.contact_details?.phones) ? r.contact_details.phones : [];
        const websites = Array.isArray(r?.contact_details?.websites) ? r.contact_details.websites : [];
        return (
          <View key={i} style={{ backgroundColor: tokens.colors.surface, borderRadius: tokens.radii.md, padding: tokens.spacing.md, marginBottom: tokens.spacing.md, ...tokens.shadows.card }}>
            <Text style={{ fontWeight: '600', color: tokens.colors.textPrimary }}>{r?.display_name}</Text>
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
            {r?.hours ? <Text style={{ color: tokens.colors.textSecondary }}>{r.hours}</Text> : null}
          </View>
        );
      })}
      {passages.map((p: any, i: number) => (
        <View key={i} style={{ backgroundColor: tokens.colors.surface, borderRadius: tokens.radii.md, padding: tokens.spacing.md, marginBottom: tokens.spacing.md, ...tokens.shadows.card }}>
          {p?.demo ? <Text style={{ color: tokens.colors.status.warning, fontWeight: '700', marginBottom: tokens.spacing.xs }}>DEMO - not real law</Text> : null}
          <Text style={{ color: tokens.colors.textPrimary }}>{p?.passage}</Text>
          <Text style={{ color: tokens.colors.textSecondary, marginTop: tokens.spacing.xs }}>{p?.citation}</Text>
        </View>
      ))}
      {data?.localized_notice ? <Text style={{ color: tokens.colors.textSecondary, marginTop: tokens.spacing.md }}>{data.localized_notice}</Text> : null}
      <AppButton mode="contained" onPress={() => navigation.goBack()} style={{ marginTop: tokens.spacing.lg }}>{t('done', 'Done')}</AppButton>
    </ScrollView>
  );
}
