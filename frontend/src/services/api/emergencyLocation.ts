import { z } from 'zod';

import { authenticatedRequest } from '../auth/accessToken';
import { coordinateSchema } from '../contracts/safetyMap';
import { ApiError } from './ApiError';

export interface LocationFix {
  position: z.infer<typeof coordinateSchema>;
  accuracy_m: number;
}

const fixSchema = z.object({
  position: coordinateSchema.strict(),
  accuracy_m: z.number().finite().min(0).max(100_000),
}).strict();
const tokenSchema = z.string().regex(/^[A-Za-z0-9_-]{43}$/);

const shareSchema = z.object({
  share_id: tokenSchema,
  position: coordinateSchema.strict(),
  accuracy_m: z.number().finite().min(0).max(100_000),
  updated_at: z.iso.datetime(),
  expires_at: z.iso.datetime(),
}).strict().refine((share) => {
  const lifetime = Date.parse(share.expires_at) - Date.parse(share.updated_at);
  return lifetime > 0 && lifetime <= 30 * 60_000;
});

export type SharedEmergencyLocation = z.infer<typeof shareSchema>;

const endpoint = '/emergency-location-shares';
const options = { credentials: 'omit', cache: 'no-store', redirect: 'error' } as const;

function validatedFix(fix: LocationFix) {
  const parsed = fixSchema.safeParse(fix);
  if (!parsed.success) throw new ApiError('validation', 'Check the location coordinates and accuracy.', 422);
  return parsed.data;
}

function sharePath(shareId: string) {
  if (!tokenSchema.safeParse(shareId).success) throw new ApiError('validation', 'Invalid location share.', 422);
  return `${endpoint}/${encodeURIComponent(shareId)}`;
}

function validateShareId(share: SharedEmergencyLocation, expected: string) {
  if (share.share_id !== expected) throw new ApiError('invalid-response', 'Unexpected location share.', 200);
  return share;
}

export const emergencyLocation = {
  async start(userId: string, fix: LocationFix) {
    return authenticatedRequest(endpoint, shareSchema, {
      ...options, expectedUserId: userId, method: 'POST', json: validatedFix(fix),
    });
  },
  async update(userId: string, shareId: string, fix: LocationFix) {
    const share = await authenticatedRequest(sharePath(shareId), shareSchema, {
      ...options, expectedUserId: userId, method: 'PATCH', json: validatedFix(fix),
    });
    return validateShareId(share, shareId);
  },
  async end(userId: string, shareId: string) {
    try {
      await authenticatedRequest(sharePath(shareId), z.void(), {
        ...options, expectedUserId: userId, method: 'DELETE',
      });
    } catch (error) {
      // The link may already have expired or been revoked by another client.
      if (!(error instanceof ApiError && error.kind === 'not-found')) throw error;
    }
  },
};
