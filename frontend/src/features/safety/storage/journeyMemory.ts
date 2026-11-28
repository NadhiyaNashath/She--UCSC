import * as SecureStore from 'expo-secure-store';
import { z } from 'zod';

import { thinPath } from '../../../services/api/journeys';
import { routeRoleSchema } from '../../../services/contracts/safetyMap';

// The journey in progress, remembered on the phone so closing the app does not
// lose it, or the way to stop sharing it. Encrypted storage, this device only;
// removed when the journey ends. Saving is best effort: a failure never stops
// a journey.

const PREFIX = 'safestep.journey';
// Small chunks stay within the secure store's value limit even in Sinhala or Tamil.
const CHUNK = 600;
const MAX_CHUNKS = 40;
const MAX_POINTS = 150;
// Older than the server keeps any journey: nothing left to resume.
const MAX_AGE_MS = 6 * 3_600_000;
const options = { keychainAccessible: SecureStore.WHEN_UNLOCKED_THIS_DEVICE_ONLY };

const point = z.object({ latitude: z.number(), longitude: z.number() });
const snapshotSchema = z.object({
  version: z.literal(1),
  userId: z.string().nullable(),
  startedAt: z.number(),
  travelMode: z.enum(['walk', 'drive']),
  route: z.object({
    id: z.string(), geometry: z.array(point).min(2), durationSeconds: z.number(), distanceMeters: z.number(),
    role: routeRoleSchema.optional(), hotspotsPassed: z.number().optional(),
  }),
  destination: z.object({ label: z.string(), coordinate: point }),
  // Present only while the journey is shared (or its arrival notice is up).
  saved: z.object({
    id: z.string(), status: z.enum(['active', 'arrived', 'stopped']), startedAt: z.string(), expiresAt: z.string(),
    sharing: z.boolean(), shareExpiresAt: z.string().nullable(),
  }).nullable(),
  share: z.object({ id: z.string(), journeyId: z.string(), trackingUrl: z.string(), expiresAt: z.string() }).nullable(),
  arrival: z.enum(['none', 'asking', 'kept', 'confirmed', 'unanswered']),
});

export type JourneySnapshot = z.infer<typeof snapshotSchema>;

// One write at a time, so a save can never undo a later clear.
let queue: Promise<unknown> = Promise.resolve();
function inOrder<T>(work: () => Promise<T>): Promise<T | null> {
  const result = queue.then(work).catch(() => null);
  queue = result;
  return result;
}

async function remove() {
  const count = Number(await SecureStore.getItemAsync(PREFIX, options)) || 0;
  await SecureStore.deleteItemAsync(PREFIX, options);
  for (let index = 0; index < Math.min(count, MAX_CHUNKS); index += 1) {
    await SecureStore.deleteItemAsync(`${PREFIX}.${index}`, options);
  }
}

export const journeyMemory = {
  save(snapshot: JourneySnapshot) {
    return inOrder(async () => {
      const geometry = thinPath(snapshot.route.geometry, MAX_POINTS);
      const text = JSON.stringify({ ...snapshot, route: { ...snapshot.route, geometry } });
      const count = Math.ceil(text.length / CHUNK);
      await remove();
      if (count > MAX_CHUNKS) return;
      for (let index = 0; index < count; index += 1) {
        await SecureStore.setItemAsync(`${PREFIX}.${index}`, text.slice(index * CHUNK, (index + 1) * CHUNK), options);
      }
      // Written last: a half-saved journey is not read back.
      await SecureStore.setItemAsync(PREFIX, String(count), options);
    });
  },

  load(): Promise<JourneySnapshot | null> {
    return inOrder(async () => {
      const count = Number(await SecureStore.getItemAsync(PREFIX, options)) || 0;
      if (count < 1 || count > MAX_CHUNKS) return null;
      let text = '';
      for (let index = 0; index < count; index += 1) {
        text += (await SecureStore.getItemAsync(`${PREFIX}.${index}`, options)) ?? '';
      }
      let parsed;
      try { parsed = snapshotSchema.safeParse(JSON.parse(text)); } catch { parsed = null; }
      if (!parsed?.success || Date.now() - parsed.data.startedAt > MAX_AGE_MS) { await remove(); return null; }
      return parsed.data;
    });
  },

  clear() {
    return inOrder(remove);
  },
};
