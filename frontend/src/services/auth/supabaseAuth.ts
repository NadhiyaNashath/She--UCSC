import type { Session, User as SupabaseUser } from '@supabase/supabase-js';
import { AppState } from 'react-native';
import { z } from 'zod';

import { env } from '../../config/env';
import { ApiError } from '../api/ApiError';
import { createApiClient } from '../api/client';
import type { AuthService, User } from '../contracts';
import { registrationSchema, signupResponseSchema, verifyEmailSchema } from '../contracts/account';
import { toAuthError, toEmailCodeError, toSignupError } from './errors';
import { assertStorageHealthy, subscribeStorageErrors } from './secureStorage';
import { getSupabaseClient } from './supabaseClient';

export const loginSchema = z.object({ email: registrationSchema.shape.email, password: z.string().min(1).max(4096) });

export function mapUser(user: SupabaseUser): User {
  const name: unknown = user.user_metadata?.display_name;
  return { id: user.id, email: user.email ?? '',
    name: typeof name === 'string' && name.trim() ? name.trim() : (user.email ?? '') };
}

export function validSession(session: Session | null): session is Session {
  return Boolean(session?.user?.id && typeof session.access_token === 'string' && /^\S+$/.test(session.access_token)
    && !/^(?:undefined|null|sb_)/.test(session.access_token) && session.expires_at
    && Number.isFinite(session.expires_at) && session.expires_at * 1000 > Date.now());
}

let revision = 0;
let installing = false;
let localSignOutInProgress = false;
let signOutReason: ApiError | undefined;
let mutations: Promise<unknown> = Promise.resolve();
let refreshLifecycle: Promise<unknown> = Promise.resolve();
const listeners = new Set<(user: User | null, error?: Error) => void>();

function serialize<T>(operation: () => Promise<T>): Promise<T> {
  const next = mutations.then(operation);
  mutations = next.catch(() => undefined);
  return next;
}

async function signOutLocally(reason?: ApiError) {
  localSignOutInProgress = true;
  signOutReason = reason;
  try {
    const { error } = await getSupabaseClient().auth.signOut({ scope: 'local' });
    assertStorageHealthy();
    if (error) throw error;
  } finally { localSignOutInProgress = false; signOutReason = undefined; }
}

function isTraveller(session: Session): boolean {
  // Usability gate only. Backend JWT verification remains the authority.
  return session.user.app_metadata?.role === 'traveller';
}

async function requireTraveller(session: Session) {
  if (isTraveller(session)) return;
  const error = new ApiError('forbidden', 'auth.errors.role', 403);
  for (const listener of listeners) listener(null, error);
  try { await signOutLocally(error); } catch { /* Fail closed even if SDK cleanup fails. */ }
  throw error;
}

type SessionResult = { data: { session: Session | null }; error: unknown };

// Shared by password login and email-code confirmation. `prepare` validates input
// (throwing a safe ApiError); `start` asks Supabase for a session.
async function establishSession<T>(
  prepare: () => T,
  start: (client: ReturnType<typeof getSupabaseClient>, value: T) => Promise<SessionResult>,
  mapError: (error: unknown) => ApiError,
): Promise<User> {
  const operation = ++revision;
  let timer: ReturnType<typeof setTimeout> | undefined;
  try {
    const value = prepare();
    const client = getSupabaseClient();
    // The SDK persists before resolving. Gate its events and serialize mutations
    // so a late timed-out success is cleaned up before a newer login starts.
    const attempt = serialize(async () => {
      if (operation !== revision) throw new ApiError('cancelled', 'Authentication was interrupted.');
      installing = true;
      try {
        const { data, error } = await start(client, value);
        assertStorageHealthy();
        if (error) throw error;
        if (operation !== revision) {
          await signOutLocally();
          throw new ApiError('cancelled', 'Authentication was interrupted.');
        }
        if (!validSession(data.session)) throw new ApiError('unauthorized', 'No valid authenticated session was returned.');
        await requireTraveller(data.session);
        const user = mapUser(data.session.user);
        for (const listener of listeners) listener(user);
        return user;
      } finally { installing = false; }
    });
    const timeout = new Promise<never>((_resolve, reject) => {
      timer = setTimeout(() => {
        if (operation === revision) revision++;
        reject(new ApiError('timeout', 'auth.errors.network'));
      }, 30_000);
    });
    return await Promise.race([attempt, timeout]);
  } catch (error) { throw mapError(error); }
  finally { if (timer !== undefined) clearTimeout(timer); }
}

export const supabaseAuth: AuthService = {
  async getSession() {
    const operation = revision;
    try {
      const { data, error } = await getSupabaseClient().auth.getSession();
      assertStorageHealthy();
      if (error) throw error;
      if (data.session) {
        await serialize(async () => {
          if (operation !== revision) throw new ApiError('cancelled', 'auth.errors.generic');
          await requireTraveller(data.session!);
        });
      }
      if (data.session && !validSession(data.session)) throw new ApiError('unauthorized', 'Your session has expired. Please log in again.');
      return data.session ? mapUser(data.session.user) : null;
    } catch (error) { throw toAuthError(error); }
  },
  async signUp(input) {
    const parsed = registrationSchema.safeParse(input);
    if (!parsed.success) throw toSignupError(new ApiError('validation', 'auth.errors.eligibility', 422));
    const { name, email, password, confirmPassword, nic } = parsed.data;
    try {
      await createApiClient(env.apiBaseUrl).request('/auth/signup', signupResponseSchema, {
        method: 'POST', json: { ...(name ? { name } : {}), email, password, confirm_password: confirmPassword, nic },
        credentials: 'omit', cache: 'no-store', redirect: 'error',
      });
    } catch (error) { throw toSignupError(error); }
    // Session establishment is handled by the screen in the subsequent UI step.
    return null;
  },
  logIn(input) {
    return establishSession(() => {
      const parsed = loginSchema.safeParse(input);
      if (!parsed.success) throw new ApiError('validation', 'Check your email and password.', 422);
      return parsed.data;
    }, (client, credentials) => client.auth.signInWithPassword(credentials), toAuthError);
  },
  verifyEmail(input) {
    return establishSession(() => {
      const parsed = verifyEmailSchema.safeParse(input);
      if (!parsed.success) throw new ApiError('validation', 'auth.errors.code', 422);
      return parsed.data;
    }, (client, { email, code }) => client.auth.verifyOtp({ email, token: code, type: 'email' }), toEmailCodeError);
  },
  async resendEmailCode(email) {
    const parsed = verifyEmailSchema.shape.email.safeParse(email);
    if (!parsed.success) throw new ApiError('validation', 'auth.errors.email', 422);
    try {
      const { error } = await getSupabaseClient().auth.resend({ type: 'signup', email: parsed.data });
      if (error) throw error;
    } catch (error) {
      const mapped = toEmailCodeError(error);
      // There is no code to be wrong here: report anything else as a generic failure.
      throw mapped.kind === 'validation' ? new ApiError('http', 'auth.errors.generic', mapped.status) : mapped;
    }
  },
  async logOut() {
    const operation = ++revision;
    try {
      await serialize(async () => {
        if (operation !== revision) throw new ApiError('cancelled', 'The session changed. Please try again.');
        await signOutLocally();
      });
    } catch (error) { throw toAuthError(error); }
  },
  subscribe(listener) {
    const client = getSupabaseClient();
    listeners.add(listener);
    const storageUnsubscribe = subscribeStorageErrors((error) => listener(null, error));
    const { data } = client.auth.onAuthStateChange((event, session) => {
      if (event === 'INITIAL_SESSION' || (installing && event !== 'SIGNED_OUT')) return;
      // No SDK calls inside the callback: those can deadlock the SDK session lock.
      if (event === 'SIGNED_OUT') {
        // Local operations already advanced the revision when requested. Their delayed SDK event
        // must not cancel a newer login that is waiting for a previous installation/logout.
        if (!localSignOutInProgress) revision++;
        if (signOutReason) listener(null, signOutReason);
        else listener(null);
      }
      else if (session && !isTraveller(session)) {
        const error = new ApiError('forbidden', 'auth.errors.role', 403);
        const rejection = ++revision;
        listener(null, error);
        // Do not await an SDK call inside its callback: queue cleanup outside it.
        void serialize(async () => {
          if (revision === rejection) await signOutLocally(error);
        }).catch(() => { listener(null, error); });
      }
      else listener(validSession(session) ? mapUser(session.user) : null);
    });
    let active = true;
    const refresh = (state: string | null | undefined) => {
      refreshLifecycle = refreshLifecycle.then(async () => {
        if (active && state === 'active') await client.auth.startAutoRefresh();
        else await client.auth.stopAutoRefresh();
      }).catch((error) => { if (active) listener(null, toAuthError(error)); });
    };
    refresh(AppState.currentState);
    const subscription = AppState.addEventListener('change', refresh);
    return () => {
      active = false;
      listeners.delete(listener);
      data.subscription.unsubscribe();
      storageUnsubscribe();
      subscription.remove();
      refresh('background');
    };
  },
};
