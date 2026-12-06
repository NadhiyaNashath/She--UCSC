import { findPlaceHints, matchesQuery, suggestLocation } from '../features/reporting/placeHints';
import type { PlaceSuggestion } from '../services/contracts/places';
import { searchDemoPlaces } from '../services/mocks/fixtures/places';

const place = (name: string, context = 'Colombo', latitude = 6.93, longitude = 79.85): PlaceSuggestion => ({
  id: name, name, context, coordinate: { latitude, longitude },
});

describe('finding a place in the description', () => {
  it('takes the place phrase after at, outside, near', () => {
    expect(findPlaceHints('Yesterday around 7pm at the pettah bus stand, a man followed me').queries)
      .toEqual(['pettah bus stand', 'pettah']);
    expect(findPlaceHints('outside the Kandy railway station a man grabbed my bag').queries[0])
      .toBe('kandy railway station');
    expect(findPlaceHints('A man was staring at me near Borella Junction when I waited').queries[0])
      .toBe('borella junction');
  });

  it('still finds the place when the phrase picks up a stray word', () => {
    const { queries } = findPlaceHints(
      'Last night a man kept following me from the Pettah bus stand until I got into a three-wheeler.');
    expect(queries[0]).toBe('pettah bus stand');
    expect(findPlaceHints('He grabbed me at Pettah bus stand yesterday morning').queries).toContain('pettah bus stand');
  });

  it('ignores phrases that name no particular place', () => {
    expect(findPlaceHints('A man in a grey jacket touched me on the bus at night.').queries).toEqual([]);
    expect(findPlaceHints('He followed me from my office to the bus stop.').queries).toEqual([]);
    expect(findPlaceHints('It happened at about 9pm in front of everyone.').queries).toEqual([]);
  });

  it('finds a district by name in English, Sinhala or Tamil', () => {
    const names = { kandy: ['Kandy', 'මහනුවර', 'கண்டி'] };
    expect(findPlaceHints('This happened in Kandy town', names).districtId).toBe('kandy');
    expect(findPlaceHints('මහනුවර බස් නැවතුමේදී', names).districtId).toBe('kandy');
    expect(findPlaceHints('கண்டி பேருந்து நிலையத்தில்', names).districtId).toBe('kandy');
  });

  it('does not read Galle Road as Galle district', () => {
    expect(findPlaceHints('A man followed me along Galle Road', { galle: ['Galle'] }).districtId).toBeUndefined();
  });

  it('accepts a search result only when it names a distinctive word of the phrase', () => {
    expect(matchesQuery(place('Pettah Central Bus Stand'), 'pettah bus stand')).toBe(true);
    expect(matchesQuery(place('Colombo Fort Railway Station'), 'pettah bus stand')).toBe(false);
  });
});

describe('suggesting a location', () => {
  const search = async (query: string) => searchDemoPlaces(query, 3);

  it('returns the matched place, searching only the short phrase', async () => {
    const searched: string[] = [];
    const found = await suggestLocation(
      'Yesterday at the Pettah bus stand a tall man kept following me and the shopkeeper saw it.',
      async (query) => { searched.push(query); return search(query); },
    );
    expect(found).toEqual({ latitude: 6.9361, longitude: 79.8565, placeName: 'Pettah Central Bus Stand' });
    expect(searched.every((query) => query.split(' ').length <= 5)).toBe(true);
    expect(searched.join(' ')).not.toContain('shopkeeper');
  });

  it('falls back to the centre of a named district', async () => {
    const found = await suggestLocation('Someone grabbed my arm in Jaffna', async () => [], { jaffna: ['Jaffna'] });
    expect(found).toEqual({ latitude: 9.66, longitude: 80.03, districtId: 'jaffna' });
  });

  it('suggests nothing when there is no place, or the search fails', async () => {
    expect(await suggestLocation('A man kept staring at me.', search)).toBeNull();
    expect(await suggestLocation('at the Pettah bus stand', async () => { throw new Error('offline'); })).toBeNull();
  });
});
