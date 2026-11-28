import enReporting from '../i18n/locales/en/reporting.json';
import enSafety from '../i18n/locales/en/safety.json';
import siReporting from '../i18n/locales/si/reporting.json';
import siSafety from '../i18n/locales/si/safety.json';
import taReporting from '../i18n/locales/ta/reporting.json';
import taSafety from '../i18n/locales/ta/safety.json';

describe('time of day categories', () => {
  it.each([
    ['en', enSafety, enReporting],
    ['si', siSafety, siReporting],
    ['ta', taSafety, taReporting],
  ])('names them the same on the map as in a report (%s)', (language, safety, reporting) => {
    const expected: Record<string, string> = { ...reporting.when.options };
    // On purpose: in Sinhala the map says "time not given", which fits a filter
    // better than the report screen's "not sure".
    if (language === 'si') delete expected.unknown;
    expect(safety.timePeriod).toMatchObject(expected);
  });

  it('keeps the Sinhala map wording for reports with no time', () => {
    expect(siSafety.timePeriod.unknown).toBe('වේලාව සඳහන් නැත');
  });
});
