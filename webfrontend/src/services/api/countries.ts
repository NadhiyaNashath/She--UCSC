import { z } from 'zod'

import { env } from '../../config/env'
import { ApiRequestError, apiGet } from './client'

const point = z.object({ lat: z.number().min(-90).max(90), lng: z.number().min(-180).max(180) })

const countrySchema = z.object({
  code: z.string(),
  name: z.string(),
  map_region: z.object({
    bounding_box: z.object({ south: z.number(), west: z.number(), north: z.number(), east: z.number() }),
    default_centre: point,
    default_zoom: z.number().int().min(0).max(22),
  }),
  // District names only. Their reference points are not used: a district must never be drawn as a place
  // where something happened.
  districts: z.record(z.string(), z.object({ names: z.record(z.string(), z.string()).default({}), centre: point.optional() })).default({}),
})

export type CountryConfig = z.infer<typeof countrySchema>

// Public endpoint: no token is sent.
export async function getCountryConfig(code: string): Promise<CountryConfig> {
  if (!env.apiBaseUrl) throw new ApiRequestError(-1)
  const result = countrySchema.safeParse(await apiGet(`/config/country/${encodeURIComponent(code.toLowerCase())}`))
  if (!result.success) throw new ApiRequestError(-2)
  return result.data
}
