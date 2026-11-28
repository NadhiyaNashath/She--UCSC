import { z } from 'zod';

import { wireCoordinateSchema } from './safetyMap';

// Place lookup for the journey planner. Proxied by the backend
// (POST /journeys/search-places), so the geocoder and any key stay off the device.

export const placeSuggestionSchema = z
  .object({
    id: z.string().min(1),
    name: z.string().min(1),
    // Area or district line shown under the name, as in a familiar map app.
    context: z.string(),
    location: wireCoordinateSchema,
    // Credit the provider asks for, shown with its results.
    attribution: z.string().nullish(),
  })
  .transform(({ location, ...place }) => ({ ...place, coordinate: location }));

export type PlaceSuggestion = z.infer<typeof placeSuggestionSchema>;

export const placeSearchResultSchema = z.object({ places: z.array(placeSuggestionSchema) });

export interface PlaceSearchRequest {
  query: string;
  limit?: number;
  lang?: 'en' | 'si' | 'ta';
}

export interface PlacesService {
  searchPlaces(request: PlaceSearchRequest): Promise<PlaceSuggestion[]>;
}
