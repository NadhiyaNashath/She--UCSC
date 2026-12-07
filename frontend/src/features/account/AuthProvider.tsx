import { useQueryClient } from '@tanstack/react-query';
import { type PropsWithChildren, useCallback, useEffect, useMemo, useRef, useState } from 'react';

import { services } from '../../services';
import type { LogInInput, RegistrationInput, User, VerifyEmailInput } from '../../services/contracts';
import { ApiError } from '../../services/api/ApiError';
import { toAuthError } from '../../services/auth/errors';
import { queryKeys } from '../../services/queryKeys';
import { AuthContext } from './authContext';

// The auth service owns the session; context mirrors only the user and safe UI state.
// Revisions prevent stale restoration/actions from replacing newer SDK events.
export function AuthProvider({ children }: PropsWithChildren) {
  const queryClient = useQueryClient();
  const [state, setState] = useState<{ status: 'loading' | 'ready'; user: User | null; error: ApiError | null }>({ status: 'loading', user: null, error: null });
  const revision = useRef(0);
  const mounted = useRef(false);
  const currentUser = useRef<User | null>(null);

  const applyUser = useCallback((user: User | null, error?: Error) => {
    revision.current++;
    if (currentUser.current?.id !== user?.id || !user) {
      void queryClient.cancelQueries({ queryKey: queryKeys.contacts });
      queryClient.removeQueries({ queryKey: queryKeys.contacts });
      void queryClient.cancelQueries({ queryKey: queryKeys.reportHistory });
      queryClient.removeQueries({ queryKey: queryKeys.reportHistory });
    }
    currentUser.current = user;
    setState({ status: 'ready', user, error: error ? toAuthError(error) : null });
  }, [queryClient]);

  useEffect(() => {
    let active = true;
    mounted.current = true;
    const initialRevision = ++revision.current;
    let unsubscribe: (() => void) | undefined;
    const fail = (error: unknown) => {
      if (active && revision.current === initialRevision) applyUser(null, toAuthError(error));
    };
    try {
      unsubscribe = services.auth.subscribe?.((user, error) => { if (active) applyUser(user, error); });
      void services.auth.getSession()
        .then((user) => { if (active && revision.current === initialRevision) applyUser(user); })
        .catch(fail);
    } catch (error) { fail(error); }
    return () => { active = false; mounted.current = false; revision.current++; unsubscribe?.(); };
  }, [applyUser]);

  // Password login and email-code confirmation both end with a new session.
  const establish = useCallback(async (start: () => Promise<User>) => {
    const request = ++revision.current;
    const user = await start();
    if (!mounted.current) throw new ApiError('cancelled', 'Authentication was interrupted.');
    if (revision.current === request) applyUser(user);
    else if (currentUser.current?.id !== user.id) throw new ApiError('cancelled', 'The session changed during login.');
    return user;
  }, [applyUser]);

  const logIn = useCallback((input: LogInInput) => establish(() => services.auth.logIn(input)), [establish]);

  const verifyEmail = useCallback(
    (input: VerifyEmailInput) => establish(() => services.auth.verifyEmail(input)), [establish]);

  const resendEmailCode = useCallback((email: string) => services.auth.resendEmailCode(email), []);

  const signUp = useCallback(async (input: RegistrationInput) => {
    revision.current++;
    await services.auth.signUp(input);
    if (!mounted.current) throw new ApiError('cancelled', 'Authentication was interrupted.');
    return null;
  }, []);

  const logOut = useCallback(async () => {
    const request = ++revision.current;
    await services.auth.logOut();
    if (mounted.current && revision.current === request) applyUser(null);
  }, [applyUser]);

  const requestLogin = useCallback(() => {
    if (currentUser.current) {
      void logOut().catch((error) => { if (mounted.current) applyUser(null, toAuthError(error)); });
    }
  }, [applyUser, logOut]);

  const value = useMemo(
    () => ({ ...state, logIn, signUp, verifyEmail, resendEmailCode, logOut, requestLogin }),
    [state, logIn, signUp, verifyEmail, resendEmailCode, logOut, requestLogin],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
