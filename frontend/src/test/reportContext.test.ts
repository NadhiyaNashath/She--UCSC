import { reportContext, contextPeriod } from '../features/reporting/reportContext';
import type { ReportingDraft } from '../features/reporting/reportDraftState';
import { editReportingDraft } from '../features/reporting/reportDraftState';
import type { ReportContextAssessment } from '../services/contracts/reporting';

function draft(context?: ReportContextAssessment): ReportingDraft {
  return {
    draftId: 'draft', operationId: 'operation', sourceRevision: 1, confirmedText: 'Fictional report',
    inputMethod: 'text', timePeriod: 'unknown', consentChoice: 'anonymous', createAttemptStatus: 'none',
    preparedResult: {
      redactedText: 'Fictional report', englishText: 'Fictional report', language: 'en',
      translationStatus: 'not_required', preparationId: 'prep', expiresAt: '2099-01-01T00:00:00Z', demo: false,
      integrityContext: context,
    },
  };
}

describe('required report context', () => {
  it('clears old answers when the user changes the report description', () => {
    const original = { ...draft(), followUpPeriod: 'night' as const, streetLighting: 'working' as const };
    const edited = editReportingDraft(original, { confirmedText: 'Different description' }, () => 'next-operation');
    expect(edited.followUpPeriod).toBeUndefined();
    expect(edited.streetLighting).toBeUndefined();
    expect(edited.preparedResult).toBeUndefined();
  });
  it.each([
    ['17:30', 'evening', false], ['18:00', 'evening', true], ['05:00', 'morning', true],
    ['06:00', 'morning', false], ['14:00', 'night', false], [null, 'evening', true],
    [null, 'night', true], [null, 'late_night', true], [null, 'morning', false],
  ] as const)('uses exact time first: %s / %s', (clock, period, required) => {
    const result = reportContext(draft({ status: 'assessed', clock_time: clock, period, street_lighting: null }));
    expect(result.lightingRequired).toBe(required);
    expect(result.askTime).toBe(false);
    expect(result.complete).toBe(!required);
  });

  it('asks neither question if description provides night time and streetlights', () => {
    const result = reportContext(draft({ status: 'assessed', clock_time: '21:00', period: 'night', street_lighting: 'dim' }));
    expect(result).toMatchObject({ askTime: false, askLighting: false, complete: true, lighting: 'dim' });
  });

  it('requires manual time if the model fails and then lighting if evening is chosen', () => {
    const original = draft({ status: 'unavailable', clock_time: null, period: null, street_lighting: null });
    expect(reportContext(original)).toMatchObject({ askTime: true, askLighting: false, complete: false });
    const night = { ...original, followUpPeriod: 'evening' as const };
    expect(reportContext(night)).toMatchObject({ askTime: true, askLighting: true, complete: false });
    expect(reportContext({ ...night, streetLighting: 'working' })).toMatchObject({ complete: true });
    expect(reportContext({ ...night, followUpPeriod: 'afternoon' })).toMatchObject({ complete: true, lightingRequired: false });
  });

  it.each([[0, 'late_night'], [5, 'morning'], [12, 'afternoon'], [17, 'evening'], [21, 'night']])(
    'preserves the existing %s hour period boundary', (hour, period) => {
      expect(contextPeriod(`${String(hour).padStart(2, '0')}:00`)).toBe(period);
    },
  );
});
