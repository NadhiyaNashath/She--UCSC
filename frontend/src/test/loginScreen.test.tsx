import { act, fireEvent, screen } from '@testing-library/react-native';

import { env } from '../config/env';
import { AuthContext, type AuthContextValue } from '../features/account/authContext';
import { AuthScreen } from '../features/account/screens/AuthScreen';
import i18n from '../i18n';
import { getSupabaseClient } from '../services/auth/supabaseClient';
import { supabaseAuth } from '../services/auth/supabaseAuth';
import { renderWithProviders } from './renderWithProviders';

jest.mock('../services/auth/supabaseClient', () => ({ getSupabaseClient: jest.fn() }));

it('shows a translated network error and re-enables login after the app timeout', async () => {
  const original = { ...env };
  await i18n.changeLanguage('en');
  let finish!: (value: unknown) => void;
  const auth = {
    signInWithPassword: jest.fn(() => new Promise((resolve) => { finish = resolve; })),
    signOut: jest.fn(async () => ({ error: null })),
  };
  jest.mocked(getSupabaseClient).mockReturnValue({ auth } as unknown as ReturnType<typeof getSupabaseClient>);
  const context: AuthContextValue = {
    status: 'ready', user: null, error: null, 
    logIn: (input) => supabaseAuth.logIn(input), signUp: async () => null,
    verifyEmail: async () => { throw new Error('unused'); }, resendEmailCode: async () => undefined,
    logOut: async () => undefined, requestLogin: () => undefined,
  };
  const view = await renderWithProviders(<AuthContext.Provider value={context}><AuthScreen /></AuthContext.Provider>, { signedIn: false });
  try {
    await fireEvent.changeText(screen.getByLabelText('Email'), 'traveller@example.invalid');
    await fireEvent.changeText(screen.getByLabelText('Password'), 'Fictional123');
    jest.useFakeTimers();
    await fireEvent.press(screen.getAllByText('Log in').slice(-1)[0]);
    expect(screen.getByLabelText('Password').props.editable).toBe(false);
    await act(async () => { await jest.advanceTimersByTimeAsync(30_000); });
    expect(screen.getByText("We couldn't connect. Check your connection and try again.")).toBeTruthy();
    expect(screen.getByLabelText('Password').props.editable).not.toBe(false);
    // Release the SDK request so its late-session cleanup cannot leak into another test.
    finish({ data: { session: null }, error: null });
    await act(async () => { await jest.advanceTimersByTimeAsync(0); });
  } finally {
    jest.useRealTimers(); Object.assign(env, original); await view.unmount(); view.queryClient.clear();
  }
});
