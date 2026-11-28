import { useTranslation } from 'react-i18next';

import { Pill } from './SafetyUi';

// How many reported areas a route passes. None means nothing was reported there,
// which is a lack of data: it is never shown as good news.
export function AreaPill({ count }: { count: number }) {
  const { t } = useTranslation('safety');
  return (
    <Pill tone={count > 0 ? 'coral' : 'neutral'} icon={count > 0 ? 'map-marker-alert' : 'help-circle-outline'}
      label={t('routes.hotspotsPassed', { count })} />
  );
}
