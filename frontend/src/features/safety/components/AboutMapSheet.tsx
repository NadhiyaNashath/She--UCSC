import { useTranslation } from 'react-i18next';

import type { HotspotsResult } from '../../../services/contracts';
import { BottomSheet } from './BottomSheet';
import { MapEvidenceNotice } from './MapEvidenceNotice';

interface AboutMapSheetProps {
  visible: boolean;
  onClose: () => void;
  result: HotspotsResult;
  walkingFollowsRoads: boolean;
}

// "About the map", opened from the button at the end of the page.
export function AboutMapSheet({ visible, onClose, result, walkingFollowsRoads }: AboutMapSheetProps) {
  const { t } = useTranslation('safety');
  return (
    <BottomSheet visible={visible} title={t('map.aboutTitle')} closeLabel={t('map.closeAbout')}
      onClose={onClose} backdropTestID="about-backdrop">
      <MapEvidenceNotice result={result} walkingFollowsRoads={walkingFollowsRoads} />
    </BottomSheet>
  );
}
