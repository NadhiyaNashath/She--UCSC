import type { ReportService } from '../contracts/incident';
import { ApiError } from './ApiError';

/**
 * @deprecated The legacy screen flow cannot satisfy prepare/create. Retained
 * only so existing imports compile until the reporting screens migrate.
 */
export const submitApiReport: ReportService['submitReport'] = async () => {
  throw new ApiError('not-implemented', 'The legacy report submission flow is disabled.');
};
