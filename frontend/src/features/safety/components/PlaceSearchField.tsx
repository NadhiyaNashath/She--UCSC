import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { StyleSheet, View } from 'react-native';
import { ActivityIndicator, Divider, List, Surface, TextInput } from 'react-native-paper';

import { services } from '../../../services';
import type { PlaceSuggestion } from '../../../services/contracts';
import { tokens } from '../../../shared/theme/tokens';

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
  // Tells the parent while a suggestion list is showing under this field.
  onSuggestionsChange?: (open: boolean) => void;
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
  onSuggestionsChange,
}: PlaceSearchFieldProps) {
  const { t } = useTranslation('safety');
  const [query, setQuery] = useState('');
  const [suggestions, setSuggestions] = useState<PlaceSuggestion[]>([]);
  const [searching, setSearching] = useState(false);
  const [open, setOpen] = useState(false);
  // Distinct from an honest empty result: the search itself could not be
  // reached, so the message should not imply the place does not exist.
  const [searchFailed, setSearchFailed] = useState(false);
  const { i18n } = useTranslation();
  const lang = (['en', 'si', 'ta'] as const).find((code) => i18n.language.startsWith(code)) ?? 'en';

  const searchable = open && query.trim().length >= 2;
  // Derived rather than cleared in the effect, so a short query simply shows
  // nothing instead of triggering another render pass.
  const visible = searchable ? suggestions : [];

  useEffect(() => { onSuggestionsChange?.(searchable); }, [searchable, onSuggestionsChange]);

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
    }, 250);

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

  return (
    <View style={styles.container}>
      <TextInput
        mode="outlined"
        dense
        label={label}
        testID={testID}
        value={open ? query : value}
        placeholder={placeholder}
        onFocus={() => { setOpen(true); onFocus?.(); }}
        onChangeText={setQuery}
        left={icon ? <TextInput.Icon icon={icon} /> : undefined}
        right={
          value || query ? (
            <TextInput.Icon
              icon="close"
              accessibilityLabel={t('planner.clearField', { field: label })}
              onPress={() => { setQuery(''); setSuggestions([]); setOpen(false); onClear(); }}
            />
          ) : undefined
        }
      />

      {searchable ? (
        <Surface elevation={2} style={styles.suggestions}>
          {searching && visible.length === 0 ? (
            <ActivityIndicator style={styles.spinner} accessibilityLabel={t('planner.searching')} />
          ) : null}
          {!searching && visible.length === 0 ? (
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
        </Surface>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  container: { gap: tokens.spacing.xs },
  suggestions: {
    borderRadius: tokens.radii.sm,
    overflow: 'hidden',
    backgroundColor: tokens.colors.surface,
  },
  spinner: { paddingVertical: tokens.spacing.md },
});
