import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { View } from 'react-native';
import { Button, Text } from 'react-native-paper';
import { z } from 'zod';

import { env } from '../../../config/env';
import { createApiClient } from '../../../services/api/client';

const warningSchema = z.object({ items: z.array(z.object({
  id: z.uuid(), country: z.string(), region: z.string(), grid_id: z.string(), incident_type: z.string(),
  latitude: z.number(), longitude: z.number(), window_days: z.number(),
})) });

export function RecurringIncidentWarnings() {
  const { t } = useTranslation('safety');
  const [expanded, setExpanded] = useState(false);
  const warnings = useQuery({
    queryKey: ['recurring-incidents', 'lk'],
    enabled: env.dataMode === 'api',
    queryFn: ({ signal }) => createApiClient(env.apiBaseUrl).request('/recurring-incidents?country=lk', warningSchema,
      { signal, cache: 'no-store' }),
    staleTime: 0, gcTime: 0, refetchInterval: 30_000,
  });
  // Never keep an old warning on screen after a failed revalidation.
  if (warnings.isError || !warnings.data?.items.length) return null;
  return <View accessibilityRole="summary" style={{ padding: 16, gap: 8 }}>
    <Text variant="titleMedium">{t('recurrence.title')}</Text>
    <Text>{t('recurrence.notice')}</Text>
    {(expanded ? warnings.data.items : warnings.data.items.slice(0, 3)).map((entry) => <Text key={entry.id}>
      {t('recurrence.area', { type: t(`issues.incident.${entry.incident_type}`),
        region: entry.region, latitude: entry.latitude.toFixed(3), longitude: entry.longitude.toFixed(3), days: entry.window_days })}
    </Text>)}
    {warnings.data.items.length > 3 && <Button onPress={() => { setExpanded(!expanded); }}>
      {t(expanded ? 'recurrence.less' : 'recurrence.more')}
    </Button>}
  </View>;
}
