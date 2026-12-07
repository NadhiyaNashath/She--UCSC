import { ApiError } from '../api/ApiError';

export function signupErrorKey(error: unknown) {
  const kind = error instanceof ApiError ? error.kind : undefined;
  if (kind === 'validation') return 'auth.errors.eligibility';
  if (kind === 'conflict') return 'auth.errors.conflict';
  if (kind === 'rate-limit') return 'auth.errors.rateLimit';
  if (kind === 'network' || kind === 'timeout') return 'auth.errors.network';
  if (kind === 'configuration') return 'auth.errors.configuration';
  return 'auth.errors.generic';
}

export function toSignupError(error: unknown): ApiError {
  // Discard all upstream messages, details, payloads and causes, even for ApiError.
  return new ApiError(error instanceof ApiError ? error.kind : 'http', signupErrorKey(error),
    error instanceof ApiError ? error.status : undefined);
}

export function toAuthError(error: unknown): ApiError {
  if (error instanceof ApiError) {
    const kind = error.kind === 'not-found' ? 'unauthorized' : error.kind;
    return new ApiError(kind, loginErrorKey(new ApiError(kind, '')), error.status);
  }
  const details = error as { status?: number; name?: string; code?: string } | null;
  if (details?.status === 429 || details?.code === 'over_request_rate_limit') {
    return new ApiError('rate-limit', 'auth.errors.rateLimit', 429);
  }
  // Supabase returns this only after the email and password were correct, so it reveals
  // nothing to someone guessing. It lets the owner enter the code we emailed them.
  if (details?.code === 'email_not_confirmed') {
    return new ApiError('email-not-confirmed', 'auth.errors.emailNotConfirmed', details.status);
  }
  // Never distinguish unknown email from incorrect password.
  if (details?.status === 400 || details?.status === 401 || details?.code === 'invalid_credentials') {
    return new ApiError('unauthorized', 'auth.errors.credentials', details?.status);
  }
  if (error instanceof TypeError || details?.name === 'AuthRetryableFetchError'
    || details?.status === 0 || details?.status === 408) {
    return new ApiError('network', 'auth.errors.network');
  }
  return new ApiError('http', 'auth.errors.generic');
}

export function loginErrorKey(error: unknown) {
  const kind = error instanceof ApiError ? error.kind : undefined;
  if (kind === 'unauthorized' || kind === 'validation' || kind === 'not-found') return 'auth.errors.credentials';
  if (kind === 'rate-limit') return 'auth.errors.rateLimit';
  if (kind === 'network' || kind === 'timeout') return 'auth.errors.network';
  if (kind === 'forbidden') return 'auth.errors.role';
  if (kind === 'email-not-confirmed') return 'auth.errors.emailNotConfirmed';
  if (kind === 'configuration') return 'auth.errors.configuration';
  return 'auth.errors.generic';
}

// Confirmation-code errors: a wrong or expired code is one message, so the screen
// never says which. Upstream messages are discarded.
export function toEmailCodeError(error: unknown): ApiError {
  if (error instanceof ApiError) {
    if (error.kind === 'validation') return new ApiError('validation', 'auth.errors.code', error.status);
    return new ApiError(error.kind, loginErrorKey(error), error.status);
  }
  const details = error as { status?: number; name?: string; code?: string } | null;
  if (details?.status === 429 || details?.code === 'over_email_send_rate_limit' || details?.code === 'over_request_rate_limit') {
    return new ApiError('rate-limit', 'auth.errors.codeRateLimit', 429);
  }
  if (details?.code === 'otp_expired' || details?.status === 400 || details?.status === 401 || details?.status === 403) {
    return new ApiError('validation', 'auth.errors.code', details?.status);
  }
  if (error instanceof TypeError || details?.name === 'AuthRetryableFetchError'
    || details?.status === 0 || details?.status === 408) {
    return new ApiError('network', 'auth.errors.network');
  }
  return new ApiError('http', 'auth.errors.generic');
}
