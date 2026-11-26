import { ApiError } from '../../services/api/ApiError';

export function reportErrorKey(error: unknown) {
  if (error instanceof ApiError && error.outcomeUncertain) return 'errors.uncertain';
  if (error instanceof ApiError && error.reportError?.message_key.startsWith('reporting.')) {
    return error.reportError.message_key.slice('reporting.'.length);
  }
  const kind = error instanceof ApiError ? error.kind : 'server';
  const key = kind === 'unauthorized' ? 'unauthorized'
    : kind === 'forbidden' ? 'forbidden'
      : kind === 'validation' ? 'validation'
        : kind === 'rate-limit' ? 'rateLimit'
          : kind === 'timeout' || kind === 'network' || kind === 'invalid-response' ? 'uncertain'
            : kind === 'cancelled' ? 'accountChanged' : 'generic';
  return `errors.${key}`;
}
