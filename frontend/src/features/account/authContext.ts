import { createContext, useContext } from 'react';

import type { LogInInput, RegistrationInput, User, VerifyEmailInput } from '../../services/contracts';
import type { ApiError } from '../../services/api/ApiError';

export type AuthMode = 'login' | 'signup';

export interface AuthContextValue {
  // `loading` only until the first session check resolves.
  status: 'loading' | 'ready';
  user: User | null;
  error: ApiError | null;
  logIn: (input: LogInInput) => Promise<User>;
  signUp: (input: RegistrationInput) => Promise<null>;
  // Confirms a new account with the emailed code, then signs in.
  verifyEmail: (input: VerifyEmailInput) => Promise<User>;
  resendEmailCode: (email: string) => Promise<void>;
  logOut: () => Promise<void>;
  // Backend 401 recovery: discard the current session and return to Auth.
  requestLogin: () => void;
}

export const AuthContext = createContext<AuthContextValue | undefined>(undefined);

export function useAuth(): AuthContextValue {
  const value = useContext(AuthContext);
  if (!value) throw new Error('useAuth must be used inside AuthProvider');
  return value;
}
