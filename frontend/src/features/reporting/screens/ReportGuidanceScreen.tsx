import { useEffect, useState } from 'react';
import { useNavigation, useRoute } from '@react-navigation/native';
import { useTranslation } from 'react-i18next';
import { ActivityIndicator, Linking, Pressable, ScrollView, Text, View } from 'react-native';
import { tokens } from '../../../shared/theme/tokens';
import { AppButton } from '../../../shared/components/AppButton';

type GuidanceState = 'loading' | 'ready' | 'empty' | 'error';

export function ReportGuidanceScreen() {
  const { t } = useTranslation('reporting');
  const route = useRoute<any>();
  const navigation = useNavigation<any>();
  const reportId = route.params?.reportId as string;
  const [state, setState] = useState<GuidanceState>('loading');
  const [data, setData] = useState<any>(null);
  const [tries, setTries] = useState(0);

  useEffect(() => {
    let cancelled = false;
    let timer: any;
    const fetchOnce = async () => {
      try {
        const res = await fetch(`/reports/${reportId}/guidance`);
        if (!res.ok) throw new Error('fetch_failed');
        const json = await res.json();
        if (cancelled) return;
        if (json?.status === 'not_ready') {
          if (tries < 10) {
            setTries((x) => x + 1);
            timer = setTimeout(fetchOnce, 3000);
          } else {
            setState('error');
          }
        } else if (json?.status === 'empty') {
          setState('empty');
        } else {
          setData(json);
          setState('ready');
        }
      } catch (e) {
        if (!cancelled) setState('error');
      }
    };
    fetchOnce();
    return () => { cancelled = true; if (timer) clearTimeout(timer); };
  }, [reportId, tries]);

  if (state === 'loading') {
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
        <AppButton mode="contained" onPress={() => { setTries(0); setState('loading'); }}>{t('guidance.retry', 'Retry')}</AppButton>
      </View>
    );
  }
  if (state === 'empty') {
    return (
      <View style={{ flex: 1, alignItems: 'center', justifyContent: 'center', padding: tokens.spacing.lg, backgroundColor: tokens.colors.screenBackground }}>
        <Text style={{ color: tokens.colors.textSecondary }}>{t('guidance.empty', 'Nothing to show yet.')}</Text>
        <AppButton mode="contained" onPress={() => navigation.goBack()} style={{ marginTop: tokens.spacing.md }}>{t('done', 'Done')}</AppButton>
      </View>
    );
  }
  const passages = data?.legal_passages ?? [];
  const resources = data?.support_resources ?? [];
  const emergencyState = data?.emergency_state;
  return (
    <ScrollView style={{ flex: 1, backgroundColor: tokens.colors.screenBackground }} contentContainerStyle={{ padding: tokens.spacing.md }}>
      {emergencyState === 'not_configured' ? (
        <Text style={{ color: tokens.colors.textSecondary, marginBottom: tokens.spacing.md }}>{t('guidance.noEmergencyListed', 'Emergency help is not listed for this report.')}</Text>
      ) : null}
      {resources.map((r: any, i: number) => (
        <View key={i} style={{ backgroundColor: tokens.colors.surface, borderRadius: tokens.radii.md, padding: tokens.spacing.md, marginBottom: tokens.spacing.md, ...tokens.shadows.card }}>
          <Text style={{ fontWeight: '600', color: tokens.colors.textPrimary }}>{r.name}</Text>
          {r.phone ? <Pressable onPress={() => Linking.openURL(`tel:${r.phone}`)}><Text style={{ color: tokens.colors.navy }}>{r.phone}</Text></Pressable> : null}
          {r.hours ? <Text style={{ color: tokens.colors.textSecondary }}>{r.hours}</Text> : null}
          {Array.isArray(r.languages) ? <Text style={{ color: tokens.colors.textSecondary }}>{r.languages.join(', ')}</Text> : null}
        </View>
      ))}
      {passages.map((p: any, i: number) => (
        <View key={i} style={{ backgroundColor: tokens.colors.surface, borderRadius: tokens.radii.md, padding: tokens.spacing.md, marginBottom: tokens.spacing.md, ...tokens.shadows.card }}>
          {p.demo ? <Text style={{ color: tokens.colors.status.warning, fontWeight: '700', marginBottom: tokens.spacing.xs }}>DEMO - not real law</Text> : null}
          <Text style={{ color: tokens.colors.textPrimary }}>{p.passage}</Text>
          <Text style={{ color: tokens.colors.textSecondary, marginTop: tokens.spacing.xs }}>{p.citation}</Text>
        </View>
      ))}
      {data?.legal_notice ? <Text style={{ color: tokens.colors.textSecondary, marginTop: tokens.spacing.md }}>{data.legal_notice}</Text> : null}
      <AppButton mode="contained" onPress={() => navigation.goBack()} style={{ marginTop: tokens.spacing.lg }}>{t('done', 'Done')}</AppButton>
    </ScrollView>
  );
}
