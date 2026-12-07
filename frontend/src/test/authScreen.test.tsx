import { fireEvent, screen, waitFor } from '@testing-library/react-native';
import { useState } from 'react';

import { RootNavigator } from '../app/navigation/RootNavigator';
import { env } from '../config/env';
import { AuthContext, type AuthContextValue } from '../features/account/authContext';
import { AuthScreen } from '../features/account/screens/AuthScreen';
import i18n from '../i18n';
import { ApiError } from '../services/api/ApiError';
import type { User } from '../services/contracts/account';
import { renderWithProviders } from './renderWithProviders';

const exampleUser: User = { id: 'fictional-traveller', name: 'Nickname', email: 'traveller@example.invalid' };
type SignupValues = { name?: string; password?: string; confirmation?: string; nic?: string };

function SessionHarness({ context }: { context: AuthContextValue }) {
  const [user, setUser] = useState<User | null>(null);
  return <AuthContext.Provider value={{ ...context, user, logIn: async (input) => {
    const authenticated = await context.logIn(input);
    setUser(authenticated);
    return authenticated;
  } }}><RootNavigator /></AuthContext.Provider>;
}

describe('traveller auth form', () => {
  const original = { ...env };
  let context: AuthContextValue;
  let view: Awaited<ReturnType<typeof renderWithProviders>>;
  beforeEach(async () => {

    await i18n.changeLanguage('en');
    context = {
      status: 'ready', user: null, error: null, 
      signUp: jest.fn(async () => null), logIn: jest.fn(async () => exampleUser),
      verifyEmail: jest.fn(async () => exampleUser), resendEmailCode: jest.fn(async () => undefined),
      logOut: async () => undefined, requestLogin: () => undefined,
    };
  });
  afterEach(async () => {
    if (view) { await view.unmount(); view.queryClient.clear(); }
    Object.assign(env, original); jest.restoreAllMocks();
  });
  async function mount(navigation = false, signup = true) {
    view = await renderWithProviders(navigation ? <SessionHarness context={context} />
      : <AuthContext.Provider value={context}><AuthScreen /></AuthContext.Provider>, { signedIn: false });
    if (signup) await fireEvent.press(screen.getAllByText('Create account')[0]);
  }
  async function fill({ name = '', password = 'Fictional123', confirmation, nic = '955501234V' }: SignupValues = {}) {
    await fireEvent.changeText(screen.getByLabelText('Name'), name);
    await fireEvent.changeText(screen.getByLabelText('Email'), exampleUser.email);
    await fireEvent.changeText(screen.getByLabelText('Password'), password);
    await fireEvent.changeText(screen.getByLabelText('Confirm password'), confirmation ?? password);
    await fireEvent.changeText(screen.getByLabelText('NIC number'), nic);
  }
  const submit = () => fireEvent.press(screen.getAllByText('Create account').slice(-1)[0]);

  it('shows the requested field order without optional-name, nickname, phone or NIC notes', async () => {
    await mount();
    const inputs = screen.getAllByLabelText(/^(Name|Email|Password|Confirm password|NIC number)$/);
    expect(inputs.map((input) => input.props.accessibilityLabel)).toEqual([
      'Name', 'Email', 'Password', 'Confirm password', 'NIC number',
    ]);
    expect(screen.queryByText('A nickname is fine')).toBeNull();
    expect(screen.queryByLabelText('Phone number')).toBeNull();
    expect(screen.queryByText(/We use your NIC only/)).toBeNull();
    expect(inputs.map((input) => input.props.returnKeyType)).toEqual(['next', 'next', 'next', 'next', 'done']);
  });

  it('logs in automatically after signup with an optional blank name', async () => {
    await mount(); await fill(); await submit();
    await waitFor(() => expect(context.logIn).toHaveBeenCalledWith({ email: exampleUser.email, password: 'Fictional123' }));
    expect(context.signUp).toHaveBeenCalledWith({ name: undefined, email: exampleUser.email,
      password: 'Fictional123', confirmPassword: 'Fictional123', nic: '955501234V' });
    expect(jest.mocked(context.signUp).mock.invocationCallOrder[0]).toBeLessThan(jest.mocked(context.logIn).mock.invocationCallOrder[0]);
    for (const label of ['Password', 'Confirm password', 'NIC number']) expect(screen.getByLabelText(label).props.value).toBe('');
  });

  it('uses the existing navigation to show Home after signup and login', async () => {
    await mount(true); await fill({ name: ' Nickname ' }); await submit();
    expect(await screen.findByText('Tap for emergency help')).toBeTruthy();
    expect(screen.queryByLabelText('Confirm password')).toBeNull();
  });

  it('falls back to login with email and cleared secrets when auto-login fails', async () => {
    jest.mocked(context.logIn).mockRejectedValueOnce(new Error('private SDK diagnostic'));
    await mount(); await fill(); await submit();
    expect(await screen.findByText('Your account is ready. Please log in to continue.')).toBeTruthy();
    expect(screen.getByText('Welcome back')).toBeTruthy();
    expect(screen.getByLabelText('Email').props.value).toBe(exampleUser.email);
    expect(screen.getByLabelText('Password').props.value).toBe('');
    await fireEvent.press(screen.getAllByText('Create account')[0]);
    expect(screen.getByLabelText('Confirm password').props.value).toBe('');
    expect(screen.getByLabelText('NIC number').props.value).toBe('');
    expect(screen.queryByText('private SDK diagnostic')).toBeNull();
  });

  it.each<[SignupValues, string]>([
    [{ confirmation: 'Another123' }, "Passwords don't match."],
    [{ password: 'lettersOnly' }, 'Use 8 to 72 characters, with letters and numbers.'],
    [{ password: '12345678' }, 'Use 8 to 72 characters, with letters and numbers.'],
    [{ password: 'Short1' }, 'Use 8 to 72 characters, with letters and numbers.'],
    [{ password: 'A1' + 'a'.repeat(71) }, 'Use 8 to 72 characters, with letters and numbers.'],
    [{ nic: 'invalid' }, 'Enter a valid NIC number.'],
    [{ name: 'A'.repeat(61) }, 'Use a name of up to 60 characters.'],
  ])('shows field errors and keeps values for correction (%j)', async (values, message) => {
    await mount(); await fill(values); await submit();
    expect(await screen.findByText(message)).toBeTruthy();
    expect(context.signUp).not.toHaveBeenCalled(); expect(context.logIn).not.toHaveBeenCalled();
    expect(screen.getByLabelText('Password').props.value).toBe(values.password ?? 'Fictional123');
    expect(screen.getByLabelText('NIC number').props.value).toBe(values.nic ?? '955501234V');
  });

  it('submits signup with Done on NIC, preserving format normalization', async () => {
    await mount(); await fill({ nic: ' 95 5501234v ' });
    await fireEvent(screen.getByLabelText('NIC number'), 'submitEditing', { nativeEvent: {} });
    await waitFor(() => expect(context.signUp).toHaveBeenCalledWith(expect.objectContaining({ nic: '955501234V' })));
  });

  it('shows only email/password on login and submits with Done', async () => {
    await mount(false, false);
    expect(screen.getAllByLabelText(/^(Name|Email|Password|Confirm password|NIC number)$/).map((input) => input.props.accessibilityLabel)).toEqual(['Email', 'Password']);
    await fireEvent.changeText(screen.getByLabelText('Email'), exampleUser.email);
    await fireEvent.changeText(screen.getByLabelText('Password'), 'Fictional123');
    expect(screen.getByLabelText('Password').props.returnKeyType).toBe('done');
    await fireEvent(screen.getByLabelText('Password'), 'submitEditing', { nativeEvent: {} });
    await waitFor(() => expect(context.logIn).toHaveBeenCalledWith({ email: exampleUser.email, password: 'Fictional123' }));
  });

  it('clears all sensitive fields on switching tabs and remounting', async () => {
    await mount(); await fill();
    await fireEvent.press(screen.getAllByText('Log in')[0]);
    expect(screen.getByLabelText('Password').props.value).toBe('');
    await fireEvent.press(screen.getAllByText('Create account')[0]);
    for (const label of ['Password', 'Confirm password', 'NIC number']) expect(screen.getByLabelText(label).props.value).toBe('');
    await fill(); await view.unmount(); await mount();
    for (const label of ['Password', 'Confirm password', 'NIC number']) expect(screen.getByLabelText(label).props.value).toBe('');
  });

  it('sets privacy attributes on passwords and NIC', async () => {
    await mount();
    for (const label of ['Password', 'Confirm password']) {
      expect(screen.getByLabelText(label).props).toMatchObject({ secureTextEntry: true, autoComplete: 'new-password', autoCorrect: false, spellCheck: false });
    }
    expect(screen.getByLabelText('NIC number').props).toMatchObject({ autoCorrect: false, spellCheck: false,
      autoComplete: 'off', autoCapitalize: 'characters', importantForAutofill: 'no' });
    await fireEvent.press(screen.getAllByText('Log in')[0]);
    expect(screen.getByLabelText('Password').props.autoComplete).toBe('current-password');
    expect(screen.getByLabelText('Email').props).toMatchObject({ autoCorrect: false, autoCapitalize: 'none' });
  });

  it('shows translated backend validation errors without clearing correctable input', async () => {
    jest.mocked(context.signUp).mockRejectedValueOnce(new ApiError('validation', 'private backend detail', 422));
    await mount(); await fill(); await submit();
    expect(await screen.findByText("We couldn't verify eligibility from the details provided. Please check them and try again.")).toBeTruthy();
    expect(screen.getByLabelText('Password').props.value).toBe('Fictional123');
    expect(screen.queryByText('private backend detail')).toBeNull();
  });

  it('does not start auto-login if signup completes after unmount', async () => {
    let finish!: (value: null) => void;
    jest.mocked(context.signUp).mockImplementationOnce(() => new Promise((resolve) => { finish = resolve; }));
    await mount(); await fill(); await submit();
    await view.unmount(); finish(null);
    await Promise.resolve(); await Promise.resolve();
    expect(context.logIn).not.toHaveBeenCalled();
  });

  describe('email confirmation', () => {
    const unconfirmed = () => new ApiError('email-not-confirmed', 'auth.errors.emailNotConfirmed', 400);

    it('asks for the emailed code after signup, then confirms and signs in', async () => {
      jest.mocked(context.logIn).mockRejectedValueOnce(unconfirmed());
      await mount(); await fill(); await submit();
      expect(await screen.findByText('Confirm your email')).toBeTruthy();
      expect(screen.getByText(`We sent a code to ${exampleUser.email}. Enter it here to finish creating your account.`)).toBeTruthy();
      // Signup just sent a code: wait before offering another.
      expect(screen.getByText('Send a new code in 60s')).toBeTruthy();
      expect(screen.queryByLabelText('Password')).toBeNull();
      expect(screen.getByLabelText('Confirmation code').props).toMatchObject({ keyboardType: 'number-pad', textContentType: 'oneTimeCode' });
      await fireEvent.changeText(screen.getByLabelText('Confirmation code'), '123456');
      await fireEvent.press(screen.getByText('Confirm email'));
      await waitFor(() => expect(context.verifyEmail).toHaveBeenCalledWith({ email: exampleUser.email, code: '123456' }));
      expect(context.resendEmailCode).not.toHaveBeenCalled();
    });

    it('shows the code step for a returning unconfirmed user and can send a new code', async () => {
      jest.mocked(context.logIn).mockRejectedValueOnce(unconfirmed());
      await mount(false, false);
      await fireEvent.changeText(screen.getByLabelText('Email'), exampleUser.email);
      await fireEvent.changeText(screen.getByLabelText('Password'), 'Fictional123');
      await fireEvent.press(screen.getAllByText('Log in').slice(-1)[0]);
      expect(await screen.findByText('Confirm your email')).toBeTruthy();
      expect(screen.queryByText('Please confirm your email first.')).toBeNull();
      await fireEvent.press(screen.getByText('Send a new code'));
      await waitFor(() => expect(context.resendEmailCode).toHaveBeenCalledWith(exampleUser.email));
      expect(await screen.findByText('Code sent. Check your inbox.')).toBeTruthy();
      expect(screen.getByText('Send a new code in 60s')).toBeTruthy();
    });

    it('rejects a malformed code locally and shows a fixed message for a wrong one', async () => {
      jest.mocked(context.logIn).mockRejectedValueOnce(unconfirmed());
      jest.mocked(context.verifyEmail).mockRejectedValueOnce(new ApiError('validation', 'auth.errors.code', 403));
      await mount(); await fill(); await submit();
      await screen.findByText('Confirm your email');
      const wrong = "That code is wrong or has expired. Try again or send a new code.";
      await fireEvent.changeText(screen.getByLabelText('Confirmation code'), '12');
      await fireEvent.press(screen.getByText('Confirm email'));
      expect(await screen.findByText(wrong)).toBeTruthy();
      expect(context.verifyEmail).not.toHaveBeenCalled();
      await fireEvent.changeText(screen.getByLabelText('Confirmation code'), '654321');
      await fireEvent.press(screen.getByText('Confirm email'));
      await waitFor(() => expect(context.verifyEmail).toHaveBeenCalledTimes(1));
      expect(await screen.findByText(wrong)).toBeTruthy();
    });

    it('goes back to login with the email kept', async () => {
      jest.mocked(context.logIn).mockRejectedValueOnce(unconfirmed());
      await mount(); await fill(); await submit();
      await screen.findByText('Confirm your email');
      await fireEvent.press(screen.getByText('Back to log in'));
      expect(screen.getByText('Welcome back')).toBeTruthy();
      expect(screen.getByLabelText('Email').props.value).toBe(exampleUser.email);
      expect(screen.getByLabelText('Password').props.value).toBe('');
    });
  });
});
