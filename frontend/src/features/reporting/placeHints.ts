// Finds where an incident happened from the reporter's own description, so the When and where
// step can suggest an approximate location for her to check. Runs on the phone: only the short
// place phrase is searched (through the backend's place search), never the description itself.

import type { PlaceSuggestion } from '../../services/contracts/places';
import { districts } from './districts';

export interface PlaceHints {
  // Phrases to search for, most specific first, e.g. "pettah bus stand", then "pettah".
  queries: string[];
  // A district named in the text, used when no search finds a place.
  districtId?: (typeof districts)[number]['id'];
}

// Words that introduce a place: "at the Pettah bus stand", "outside Kandy station".
const LEAD = new Set(['at', 'in', 'on', 'near', 'outside', 'inside', 'opposite', 'behind', 'beside', 'by', 'from', 'around']);
// A phrase ends at the first of these (and at punctuation): "pettah bus stand when I ...".
const STOP = new Set([
  'and', 'or', 'but', 'when', 'while', 'as', 'then', 'so', 'because', 'who', 'which', 'that', 'where',
  'i', 'me', 'my', 'he', 'him', 'his', 'she', 'her', 'they', 'them', 'we', 'us', 'it', 'you',
  'was', 'were', 'is', 'are', 'had', 'has', 'kept', 'said', 'started', 'tried', 'came', 'got',
  'about', 'around', 'at', 'in', 'on', 'near', 'after', 'before', 'during', 'yesterday', 'today',
  'tonight', 'last', 'every', 'each', 'with', 'to', 'for', 'into', 'onto', 'by', 'from',
  'until', 'till', 'up', 'down', 'towards', 'toward', 'past', 'through', 'across', 'along', 'again',
  'also', 'just', 'only', 'still', 'even', 'never', 'not', 'all', 'very', 'too', 'there', 'here',
]);
// Words that end a place name: "Pettah bus stand", "Kandy railway station".
const PLACE_TYPES = new Set([
  'station', 'stand', 'stop', 'halt', 'terminal', 'road', 'street', 'lane', 'junction', 'market',
  'hospital', 'temple', 'church', 'mosque', 'kovil', 'park', 'beach', 'mall', 'university', 'college',
  'school', 'campus', 'hotel', 'bridge', 'roundabout', 'mawatha', 'town', 'city',
]);
const ARTICLE = new Set(['the', 'a', 'an', 'this', 'that', 'our', 'their', 'same', 'some']);
// Place types and other common words that say nothing about *which* place it was.
const GENERIC = new Set([
  'bus', 'buses', 'train', 'trains', 'railway', 'rail', 'station', 'stand', 'stop', 'halt', 'terminal',
  'road', 'street', 'lane', 'junction', 'market', 'shop', 'store', 'office', 'work', 'workplace', 'home',
  'house', 'room', 'school', 'university', 'college', 'campus', 'hospital', 'temple', 'church', 'mosque',
  'kovil', 'park', 'beach', 'mall', 'hotel', 'restaurant', 'canteen', 'class', 'classroom', 'lift',
  'elevator', 'queue', 'crowd', 'taxi', 'three-wheeler', 'tuk', 'tuk-tuk', 'van', 'car', 'bike',
  'motorbike', 'morning', 'afternoon', 'evening', 'night', 'day', 'week', 'month', 'front', 'middle',
  'back', 'way', 'place', 'area', 'city', 'town', 'village', 'public', 'private', 'toilet', 'washroom',
  'gate', 'door', 'corner', 'side', 'entrance', 'exit', 'platform', 'counter', 'bank', 'pharmacy',
  'everyone', 'people', 'group', 'meeting', 'team', 'pantry', 'kitchen', 'line', 'ticket', 'main',
  'red', 'blue', 'green', 'black', 'white', 'grey', 'gray', 'yellow', 'brown', 'dark', 'big', 'small',
  'shirt', 't-shirt', 'jacket', 'cap', 'hat', 'dress', 'saree', 'uniform', 'helmet', 'clothes',
  'pm', 'am', 'o\'clock', 'tall', 'short', 'old', 'young', 'man', 'men', 'woman', 'boy', 'boys', 'guy',
]);
const MAX_QUERIES = 4;

function cleanWord(word: string): string {
  return word.toLowerCase().replace(/^['’-]+|['’-]+$/g, '');
}

function isSpecific(word: string): boolean {
  return word.length >= 3 && !GENERIC.has(word) && !/\d/.test(word);
}

// Place phrases from "at/in/near/outside … " clauses, with their distinctive words. Every lead
// word starts its own phrase, so "around 7pm at the Pettah bus stand" still finds the bus stand.
function phrases(text: string): { phrase: string; specific: string[] }[] {
  const found: { phrase: string; specific: string[] }[] = [];
  // Clauses split at punctuation; a phrase never runs past one.
  for (const clause of text.split(/[.,;:!?()"\n]+/)) {
    const tokens = clause.split(/\s+/).map(cleanWord).filter(Boolean);
    tokens.forEach((token, index) => {
      if (!LEAD.has(token)) return;
      const words: string[] = [];
      for (const word of tokens.slice(index + 1)) {
        if (ARTICLE.has(word)) {
          if (words.length === 0) continue;
          break; // "the Kandy railway station a man …": a new noun phrase starts.
        }
        // Verbs end a place phrase: "in a grey jacket touched me".
        if (STOP.has(word) || /^[a-z]{3,}(?:ed|ing)$/.test(word) || words.length >= 5) break;
        words.push(word);
      }
      const specific = words.filter(isSpecific);
      if (specific.length > 0) found.push({ phrase: words.join(' '), specific });
    });
  }
  return found;
}

// districtNames: the district display names in every app language, keyed by district id.
export function findPlaceHints(text: string, districtNames: Record<string, string[]> = {}): PlaceHints {
  const queries: string[] = [];
  const add = (query: string) => {
    if (query.length >= 3 && !queries.includes(query) && queries.length < MAX_QUERIES) queries.push(query);
  };
  // Most specific first; shorter forms catch a stray word the phrase picked up.
  for (const { phrase, specific } of phrases(text)) {
    add(phrase);
    const words = phrase.split(' ');
    const lastType = words.map((word) => PLACE_TYPES.has(word)).lastIndexOf(true);
    if (lastType > 0) add(words.slice(0, lastType + 1).join(' '));
    add(specific.join(' '));
    specific.forEach(add);
  }
  const lower = text.toLowerCase();
  // "Galle Road" is a road in Colombo, not Galle district.
  const district = districts.find(({ id }) => [id.replace('_', ' '), ...(districtNames[id] ?? [])]
    .some((name) => {
      const wanted = name.toLowerCase();
      return Boolean(wanted) && (/^[a-z ]+$/.test(wanted)
        ? new RegExp(`\\b${wanted}\\b(?!\\s+(?:road|rd|street|mawatha))`).test(lower)
        : text.includes(name));
    }));
  return { queries, districtId: district?.id };
}

// A search result counts only if it names one of the phrase's distinctive words, so a loose
// match (a shop called "Grey" for "in a grey jacket") is never offered as the incident place.
export function matchesQuery(place: PlaceSuggestion, query: string): boolean {
  const haystack = `${place.name} ${place.context}`.toLowerCase();
  return query.split(' ').filter(isSpecific).some((word) => haystack.includes(word.slice(0, 4)));
}

export interface SuggestedLocation {
  latitude: number;
  longitude: number;
  // The place found by search, e.g. "Pettah Central Bus Stand"; absent for a district centre.
  placeName?: string;
  districtId?: PlaceHints['districtId'];
}

// The first searched place that really matches the description, else the centre of a district
// it names, else null. A failed search is not an error here: the reporter can still pick a place.
export async function suggestLocation(
  text: string,
  search: (query: string) => Promise<PlaceSuggestion[]>,
  districtNames: Record<string, string[]> = {},
): Promise<SuggestedLocation | null> {
  const hints = findPlaceHints(text, districtNames);
  for (const query of hints.queries) {
    let places: PlaceSuggestion[];
    try {
      places = await search(query);
    } catch {
      break;
    }
    const hit = places.find((place) => matchesQuery(place, query));
    if (hit) return { ...hit.coordinate, placeName: hit.name };
  }
  const district = districts.find(({ id }) => id === hints.districtId);
  return district ? { latitude: district.latitude, longitude: district.longitude, districtId: district.id } : null;
}
