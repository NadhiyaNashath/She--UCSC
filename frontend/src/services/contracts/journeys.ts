import { z } from 'zod';

import type { Coordinate, TravelMode } from './safetyMap';

// Live journey and location sharing (owner A). A journey is recorded on the
// server only when it is shared; her position leaves the phone only then.
// The share link carries a live position, so what the contact sees is limited
// to the journey itself: no account, no reports.

const journeyWireSchema = z.object({
  id: z.string().min(1),
  country: z.string(),
  region: z.string(),
  status: z.enum(['active', 'arrived', 'stopped']),
  started_at: z.string().min(1),
  expires_at: z.string().min(1),
  sharing: z.boolean(),
  share_expires_at: z.string().nullable(),
  // Still travelling well past the expected arrival. Absent from older backends.
  overdue: z.boolean().default(false),
});

export const journeySessionSchema = journeyWireSchema.transform((journey) => ({
  id: journey.id,
  status: journey.status,
  startedAt: journey.started_at,
  expiresAt: journey.expires_at,
  sharing: journey.sharing,
  shareExpiresAt: journey.share_expires_at,
  overdue: journey.overdue,
}));

// Sessions the app builds itself (and older saved ones) have no overdue flag.
export type JourneySession = Omit<z.infer<typeof journeySessionSchema>, 'overdue'> & { overdue?: boolean };

export const shareSessionSchema = z
  .object({
    id: z.string().min(1),
    journey_id: z.string().min(1),
    // Shown once. The server keeps only its hash.
    token: z.string().min(1),
    tracking_url: z.url({ protocol: /^https?$/ }),
    expires_at: z.string().min(1),
  })
  .transform((share) => ({
    id: share.id,
    journeyId: share.journey_id,
    trackingUrl: share.tracking_url,
    expiresAt: share.expires_at,
  }));

export type ShareSession = z.infer<typeof shareSessionSchema>;

export const shareStopSchema = z.object({ id: z.string().min(1), status: z.literal('stopped') });

export interface StartJourneyRequest {
  routeId: string;
  travelMode: TravelMode;
  destination: Coordinate;
  destinationLabel: string;
  geometry: Coordinate[];
  etaMinutes: number;
}

export interface JourneyContext {
  userId: string;
}

export interface JourneyService {
  start(request: StartJourneyRequest, context: JourneyContext): Promise<JourneySession>;
  // detectArrival is false once she chose to keep sharing after arriving.
  updateLocation(journeyId: string, position: Coordinate, accuracyMeters: number | null,
    context: JourneyContext, detectArrival?: boolean): Promise<JourneySession>;
  // The answer to "you've arrived": confirm, or keep sharing.
  confirmArrival(journeyId: string, confirmed: boolean, context: JourneyContext): Promise<JourneySession>;
  stop(journeyId: string, context: JourneyContext): Promise<JourneySession>;
  share(journeyId: string, context: JourneyContext): Promise<ShareSession>;
  stopSharing(shareId: string, context: JourneyContext): Promise<void>;
}
