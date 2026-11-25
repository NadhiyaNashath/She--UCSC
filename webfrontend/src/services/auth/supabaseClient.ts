import { createClient, type SupabaseClient } from '@supabase/supabase-js'

import { env } from '../../config/env'
import { AuthError } from './AuthError'

let client: SupabaseClient | undefined

export function getSupabaseClient(): SupabaseClient {
  if (client) return client
  const { supabaseUrl, supabasePublishableKey } = env
  if (!supabaseUrl || !supabasePublishableKey) throw new AuthError('configuration')
  client = createClient(supabaseUrl, supabasePublishableKey, {
    auth: {
      // Officers see case data, often on shared machines: the session lives only as long as the tab.
      storage: window.sessionStorage,
      persistSession: true,
      autoRefreshToken: true,
      // Login is email and password only; no magic links or OAuth redirects are accepted.
      detectSessionInUrl: false,
    },
  })
  return client
}
