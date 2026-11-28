import { hasReportRepetition } from '../features/reporting/reportRepetition';

describe('advisory repetition check', () => {
  it.each([
    'aaaaaaaaaaaaaa bbbbbbbbbbbb cccccccc aaaaaaa',
    'cat cat cat cat dog dog dog dog',
    'CAT cat, cat cat DOG dog dog dog',
    'a'.repeat(12),
    'aaaaaaaaaaaaaaaaaaaaa',
    'word '.repeat(20),
    'Someone followed me outside the station. '.repeat(4),
    'aaaa bbbb cccc dddd eeee ffff',
  ])('warns about strongly repetitive prepared text: %s', (text) => {
    expect(hasReportRepetition(text)).toBe(true);
  });

  it.each([
    'Someone followed me near the station. I walked towards other people.',
    'Help me' + '!'.repeat(100),
    'a'.repeat(11),
    'aaaa bbbb cccc dddd eeee fff',
    'help '.repeat(19),
    'cat cat cat dog dog dog dog',
    'cat cat cat cat dog dog bird fish',
    'help help help help help Someone followed me near the fictional station where people were waiting.',
    '[PHONE_1] '.repeat(25),
    'උදව් කරන්න. ஒருவர் என்னைப் பின்தொடர்ந்தார்.',
  ])('does not warn solely for short text, urgency or placeholders: %s', (text) => {
    expect(hasReportRepetition(text)).toBe(false);
  });
});
