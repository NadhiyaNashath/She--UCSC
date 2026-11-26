import { z } from 'zod';

import { authenticatedRequest } from '../auth/accessToken';
import type { ContactRequestContext } from '../contracts/account';
import { normalisedPhoneSchema } from '../contracts/account';
import { ApiError } from './ApiError';

const callTargetSchema = z.object({
  contact_id: z.guid(),
  name: z.string().trim().min(1).max(60),
  phone: normalisedPhoneSchema,
}).strict();

// The server resolves the saved number. No arbitrary number, location, or SOS event is submitted.
export async function getSosCallTarget(contactId: string, context: ContactRequestContext) {
  if (!context.userId) throw new ApiError('unauthorized', 'Please log in to call a saved contact.', 401);
  if (!z.guid().safeParse(contactId).success) {
    throw new ApiError('validation', 'The contact identifier is invalid.', 422);
  }
  const target = await authenticatedRequest(`/sos/call-target/${encodeURIComponent(contactId)}`, callTargetSchema, {
    expectedUserId: context.userId, signal: context.signal,
    cache: 'no-store', credentials: 'omit', redirect: 'error', timeoutMs: 10_000,
  });
  if (target.contact_id.toLowerCase() !== contactId.toLowerCase()) {
    throw new ApiError('invalid-response', 'The server returned an unexpected contact.', 200);
  }
  return target;
}
