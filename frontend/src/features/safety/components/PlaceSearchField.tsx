import { useEffect, useState, type ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { Keyboard, StyleSheet, View } from 'react-native';
import { ActivityIndicator, Divider, List, Surface, Text, TextInput } from 'react-native-paper';

import { services } from '../../../services';
import type { PlaceSuggestion } from '../../../services/contracts';
import { tokens } from '../../../shared/theme/tokens';

const MIN_QUERY_LENGTH = 3;
const TYPING_PAUSE_MS = 400;

interface PlaceSearchFieldProps {
  label: string;
  // The rail beside the field already marks start and destination, so the
  // field itself carries no icon unless one is asked for.
  icon?: string;
  value: string;
  placeholder: string;
  testID?: string;
  onSelect: (place: PlaceSuggestion) => void;
  onClear: () => void;
  onFocus?: () => void;
  // Given only for the starting point: offers the current position, as an
  // icon in the empty field and as the first choice while it is focused.
  onUseCurrentLocation?: () => void;
  locating?: boolean;
  // A control drawn inside the input box, beside its own icon.
  trailing?: ReactNode;
}

export function PlaceSearchField({
  label,
  icon,
  value,
  placeholder,
  testID,
  onSelect,
  onClear,
  onFocus,
  onUseCurrentLocation,
  locating = false,
  trailing,
}: PlaceSearchFieldProps) {
  const { t } = useTranslation('safety');
  const [query, setQuery] = useState('');
  const [suggestions, setSuggestions] = useState<PlaceSuggestion[]>([]);
  const [searching, setSearching] = useState(false);
  const [open, setOpen] = useState(false);
  const [focused, setFocused] = useState(false);
  // Distinct from an honest empty result: the search itself could not be
  // reached, so the message should not imply the place does not exist.
  const [searchFailed, setSearchFailed] = useState(false);
  const { i18n } = useTranslation();
  const lang = (['en', 'si', 'ta'] as const).find((code) => i18n.language.startsWith(code)) ?? 'en';

  // Three letters before asking, to spare the free search services.
  const searchable = open && query.trim().length >= MIN_QUERY_LENGTH;
  // Derived rather than cleared in the effect, so a short query simply shows
  // nothing instead of triggering another render pass.
  const visible = searchable ? suggestions : [];

  useEffect(() => {
    if (!searchable) return;
    let active = true;
    // Debounced so typing does not fire a lookup per keystroke.
    const timer = setTimeout(async () => {
      if (active) { setSearching(true); setSearchFailed(false); }
      try {
        const results = await services.places.searchPlaces({ query, limit: 6, lang });
        if (active) setSuggestions(results);
      } catch {
        if (active) { setSuggestions([]); setSearchFailed(true); }
      } finally {
        if (active) setSearching(false);
      }
    }, TYPING_PAUSE_MS);

    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [searchable, query, lang]);

  const handleSelect = (place: PlaceSuggestion) => {
    setQuery('');
    setSuggestions([]);
    setOpen(false);
    onSelect(place);
  };

  const useCurrentLocation = () => {
    setQuery('');
    setSuggestions([]);
    setOpen(false);
    setFocused(false);
    Keyboard.dismiss();
    onUseCurrentLocation?.();
  };
  const offerLocation = Boolean(onUseCurrentLocation) && open && focused;
  // A chosen place is drawn on one line with an ellipsis. The input itself lets
  // a long name spill onto a second line, out of its box.
  const chosen = !open && value !== '';

  const clearIcon = value || query ? (
    <TextInput.Icon
      icon="close"
      accessibilityLabel={t('planner.clearField', { field: label })}
      onPress={() => { setQuery(''); setSuggestions([]); setOpen(false); onClear(); }}
    />
  ) : undefined;
  const locationIcon = onUseCurrentLocation ? (
    <TextInput.Icon
      icon={locating ? () => <ActivityIndicator size={18} color={tokens.colors.navy} /> : 'crosshairs-gps'}
      color={tokens.colors.navy}
      accessibilityLabel={t('planner.useMyLocation')}
      forceTextInputFocus={false}
      disabled={locating}
      onPress={useCurrentLocation}
    />
  ) : undefined;

  return (
    <View style={styles.container}>
      <View>
        {/* No outline of its own: it sits in the trip card. */}
        <TextInput
          mode="flat"
          dense
          accessibilityLabel={label}
          underlineColor="transparent"
          activeUnderlineColor="transparent"
          // Without these the cursor takes the underline's colour: invisible.
          cursorColor={tokens.colors.navy}
          selectionColor={tokens.colors.navy}
          style={styles.input}
          testID={testID}
          // Keeps long place names clear of the control inside the box.
          contentStyle={trailing ? styles.roomForTrailing : undefined}
          value={open ? query : value}
          // Names the row while empty, then invites a search once focused.
          placeholder={focused ? placeholder : label}
          onFocus={() => { setOpen(true); setFocused(true); onFocus?.(); }}
          onBlur={() => setFocused(false)}
          // Typing always starts a search: after the cross or a chosen place
          // the cursor stays here, so no new focus arrives to open the field.
          onChangeText={(text) => { setOpen(true); setQuery(text); }}
          left={icon ? <TextInput.Icon icon={icon} /> : undefined}
          right={clearIcon ?? locationIcon}
          textColor={chosen ? 'transparent' : undefined}
        />
        {chosen ? (
          <View style={[styles.chosen, trailing ? styles.chosenBesideTrailing : null]} pointerEvents="none"
            // The input already reads the name out.
            accessibilityElementsHidden importantForAccessibility="no-hide-descendants">
            <Text style={styles.chosenText} numberOfLines={1} testID={testID ? `${testID}-chosen` : undefined}>
              {value}
            </Text>
          </View>
        ) : null}
        {trailing ? (
          <View style={[styles.trailing, (clearIcon ?? locationIcon) ? styles.besideIcon : null]}
            pointerEvents="box-none">
            {trailing}
          </View>
        ) : null}
      </View>

      {searchable || offerLocation ? (
        <Surface elevation={2} style={styles.suggestions}>
          {offerLocation ? (
            <List.Item
              title={t('planner.useMyLocation')}
              left={(props) => <List.Icon {...props} icon="crosshairs-gps" color={tokens.colors.navy} />}
              onPress={useCurrentLocation}
            />
          ) : null}
          {offerLocation && searchable ? <Divider /> : null}
          {searchable && searching && visible.length === 0 ? (
            <ActivityIndicator style={styles.spinner} accessibilityLabel={t('planner.searching')} />
          ) : null}
          {searchable && !searching && visible.length === 0 ? (
            <List.Item title={t(searchFailed ? 'planner.searchUnavailable' : 'planner.noResults')} titleNumberOfLines={3} />
          ) : null}
          {visible.map((place, index) => (
            <View key={place.id}>
              {index > 0 ? <Divider /> : null}
              <List.Item
                title={place.name}
                description={place.context}
                titleNumberOfLines={2}
                left={(props) => <List.Icon {...props} icon="map-marker-outline" />}
                onPress={() => handleSelect(place)}
              />
            </View>
          ))}
          {visible[0]?.attribution ? (
            <Text variant="labelSmall" style={styles.attribution}>{visible[0].attribution}</Text>
          ) : null}
        </Surface>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  container: { gap: tokens.spacing.xs },
  input: { height: 40, backgroundColor: 'transparent', fontSize: 15 },
  // Inside the row, left of the field's own icon.
  trailing: { position: 'absolute', top: 0, bottom: 0, right: 2, justifyContent: 'center' },
  besideIcon: { right: 44 },
  roomForTrailing: { paddingRight: 44 },
  // Over the input's own text, stopping short of the controls on its right.
  chosen: { position: 'absolute', top: 0, bottom: 0, left: 16, right: 48, justifyContent: 'center' },
  chosenBesideTrailing: { right: 92 },
  chosenText: { color: tokens.colors.textPrimary, fontSize: 15 },
  suggestions: {
    borderRadius: tokens.radii.sm,
    overflow: 'hidden',
    backgroundColor: tokens.colors.surface,
  },
  spinner: { paddingVertical: tokens.spacing.md },
  attribution: { color: tokens.colors.textSecondary, textAlign: 'right', padding: tokens.spacing.sm },
});
