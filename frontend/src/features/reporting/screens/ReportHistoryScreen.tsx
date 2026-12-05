import { useInfiniteQuery } from '@tanstack/react-query';
import type { NativeStackScreenProps } from '@react-navigation/native-stack';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { ActivityIndicator, FlatList, StyleSheet, View } from 'react-native';
import { Card, Text } from 'react-native-paper';
import { SafeAreaView } from 'react-native-safe-area-context';

import type { RootStackParamList } from '../../../app/navigation/navigation.types';
import { env } from '../../../config/env';
import { services } from '../../../services';
import { ApiError } from '../../../services/api/ApiError';
import { queryKeys } from '../../../services/queryKeys';
import { AppButton } from '../../../shared/components/AppButton';
import { InfoNote } from '../../../shared/components/InfoNote';
import { tokens } from '../../../shared/theme/tokens';
import { useAuth } from '../../account/authContext';
import { IntegrityStatus } from '../../integrity';

type Props = NativeStackScreenProps<RootStackParamList, 'ReportHistory'>;

export function ReportHistoryScreen({ navigation }: Props) {
  const { t, i18n } = useTranslation('reporting');
  const { user, requestLogin } = useAuth();
  const [expanded, setExpanded] = useState<string>();
  const ownerId = user?.id;
  const history = useInfiniteQuery({
    queryKey: [...queryKeys.reportHistory, ownerId],
    initialPageParam: undefined as string | undefined,
    queryFn: ({ pageParam, signal }) => {
      if (!ownerId) throw new ApiError('unauthorized', 'Sign in to view reports.', 401);
      return services.reports.listReports({ cursor: pageParam, limit: 20 }, { userId: ownerId, signal });
    },
    getNextPageParam: (last) => last.data.next_cursor ?? undefined,
    enabled: Boolean(ownerId), retry: false, gcTime: 0, staleTime: 0,
    networkMode: env.dataMode === 'mock' ? 'always' : 'online',
  });
  const unauthorized = history.error instanceof ApiError
    && (history.error.kind === 'unauthorized' || history.error.kind === 'forbidden');
  const items = !ownerId || unauthorized ? [] : history.data?.pages.flatMap((page) => page.data.items) ?? [];
  const demo = history.data?.pages.some((page) => page.mode === 'demo');

  return (
    <SafeAreaView style={styles.screen}>
      <FlatList
        data={items}
        keyExtractor={(item) => item.report_id}
        contentContainerStyle={styles.content}
        refreshing={history.isRefetching && !history.isFetchingNextPage}
        onRefresh={() => { void history.refetch(); }}
        ListHeaderComponent={(
          <View style={styles.section}>
            <AppButton mode="text" icon="arrow-left" onPress={() => { navigation.goBack(); }}>{t('history.back')}</AppButton>
            <Text variant="headlineMedium" accessibilityRole="header" style={styles.title}>{t('history.title')}</Text>
            <Text>{t('history.subtitle')}</Text>
            {demo ? <InfoNote text={t('history.demo')} /> : null}
            {history.isPending && ownerId ? <ActivityIndicator color={tokens.colors.navy} /> : null}
            {history.isError || !ownerId ? (
              <InfoNote tone="error" text={t(unauthorized || !ownerId ? 'history.signIn' : 'history.error')} />
            ) : null}
            {unauthorized || !ownerId ? (
              <AppButton mode="outlined" onPress={requestLogin}>{t('history.signInButton')}</AppButton>
            ) : (
              <AppButton mode="outlined" icon="refresh" disabled={history.isFetching}
                onPress={() => { void history.refetch(); }}>{t('history.refresh')}</AppButton>
            )}
            {history.isSuccess && items.length === 0 ? <InfoNote text={t('history.empty')} /> : null}
          </View>
        )}
        renderItem={({ item }) => (
          <Card mode="outlined" style={styles.card}>
            <Card.Content style={styles.section}>
              <Text selectable variant="titleMedium">{item.reference_code}</Text>
              <Text style={styles.muted}>{new Date(item.received_at).toLocaleString(i18n.resolvedLanguage ?? i18n.language)}</Text>
              <View style={styles.badges}>
                <View style={[styles.badge, item.status === 'withdrawn' ? styles.withdrawnBadge : styles.statusBadge]}>
                  <Text variant="labelLarge" style={styles.badgeText}>{t(`history.status.${item.status}`)}</Text>
                </View>
              </View>
              {item.status !== 'withdrawn' && item.severity ? (
                <Text>{t('history.severity', { severity: t(`history.severityLevels.${item.severity}`) })}</Text>
              ) : null}
              <Text selectable numberOfLines={expanded === item.report_id ? undefined : 2}>{item.redacted_source_text}</Text>
              {expanded === item.report_id && !['withdrawn', 'confirmed', 'dismissed'].includes(item.status) ? (
                <IntegrityStatus status={item.integrity_status} />
              ) : null}
              <AppButton mode="text" onPress={() => { setExpanded(expanded === item.report_id ? undefined : item.report_id); }}>
                {t(expanded === item.report_id ? 'history.hideText' : 'history.viewText')}
              </AppButton>
              {item.status !== 'withdrawn' ? (
                <AppButton mode="text" icon="comment-question-outline"
                  onPress={() => { navigation.navigate('ReportFollowups', { reportId: item.report_id }); }}>
                  {t('history.followups')}
                </AppButton>
              ) : null}
            </Card.Content>
          </Card>
        )}
        ListFooterComponent={history.hasNextPage ? (
          <AppButton mode="outlined" loading={history.isFetchingNextPage} disabled={history.isFetching}
            onPress={() => { void history.fetchNextPage(); }}>{t('history.more')}</AppButton>
        ) : undefined}
      />
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: tokens.colors.screenBackground },
  content: { padding: tokens.spacing.lg, gap: tokens.spacing.md, flexGrow: 1 },
  section: { gap: tokens.spacing.sm },
  title: { color: tokens.colors.navy },
  muted: { color: tokens.colors.textSecondary },
  badges: { flexDirection: 'row', flexWrap: 'wrap' },
  badge: { borderRadius: tokens.radii.md, paddingHorizontal: tokens.spacing.md, paddingVertical: tokens.spacing.xs, maxWidth: '100%' },
  statusBadge: { backgroundColor: tokens.colors.mintLight },
  withdrawnBadge: { backgroundColor: tokens.colors.border },
  badgeText: { color: tokens.colors.navy, flexShrink: 1 },
  card: { borderRadius: tokens.radii.md, backgroundColor: tokens.colors.surface, borderColor: tokens.colors.border },
});
