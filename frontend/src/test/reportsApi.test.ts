import { ApiError } from '../services/api/ApiError';
import { submitApiReport } from '../services/api/reports';
import type { ReportSubmission } from '../services/contracts/incident';

describe('deprecated report adapter', () => {
  it('rejects the legacy submission without sending its mismatched payload', async () => {
    const fetch = jest.spyOn(global, 'fetch');
    const submission: ReportSubmission = {
      description: 'Private fictional test text.',
      inputMethod: 'typed',
    };

    await expect(submitApiReport(submission)).rejects.toMatchObject({
      name: 'ApiError',
      kind: 'not-implemented',
    } satisfies Partial<ApiError>);
    expect(fetch).not.toHaveBeenCalled();
  });
});
