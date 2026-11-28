import { Platform } from 'react-native';

import { tokens } from '../../../shared/theme/tokens';

const { colors } = tokens;

// Safety-map roles on top of the brand palette. The rules from tokens.ts still
// hold: navy carries text and actions; coral marks reported areas and is never
// text; mint is calm and never text; red stays reserved for SOS and errors.
// Tints are light enough that navy text on them stays above 7:1.
export const palette = {
  navy: colors.navy,
  navySoft: '#E8EEF3', // quiet navy wash behind navy text (11:1)
  slate: colors.map.routeAlternative,
  coral: colors.coral, // reported areas: swatches and fills only
  coralDeep: colors.coralDeep, // reported-area icons and outlines on white
  coralSoft: '#FBE7E4', // reported-area pills and warnings (navy text 11:1)
  mint: colors.mint,
  mintDeep: colors.mintDeep, // calm icons on white
  mintLight: colors.mintLight, // selected and "nothing reported" pills
  mintSoft: colors.mintSoft,
  surface: colors.surface,
  border: colors.border,
  text: colors.textPrimary,
  muted: colors.textSecondary,
  onNavy: colors.textOnDark,
  onNavyMuted: '#C9DBE6', // secondary text on navy (8.6:1)
  screen: colors.screenBackground,
} as const;

// The web app sets headlines in a warm serif. The system serif stands in here,
// so no font has to be bundled; Sinhala and Tamil fall back to the system's
// own faces for those scripts.
export const displayFont = Platform.select({ ios: 'Georgia', android: 'serif', default: undefined });

// The fixed tab at the foot of the screen casts its shadow upwards, onto the
// content it sits over; the shared shadows fall downwards, where nothing shows.
export const dockShadow = {
  shadowColor: colors.navy, shadowOffset: { width: 0, height: -6 }, shadowOpacity: 0.16, shadowRadius: 14,
  elevation: 16,
} as const;
