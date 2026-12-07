import { type ComponentRef, useCallback, useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { KeyboardAvoidingView, Platform, ScrollView, StyleSheet, type TextInputInstance, View } from 'react-native';
import { HelperText, SegmentedButtons, Text, TextInput } from 'react-native-paper';
import { SafeAreaView } from 'react-native-safe-area-context';

import { ApiError } from '../../../services/api/ApiError';
import { registrationSchema, verifyEmailSchema } from '../../../services/contracts/account';
import { loginSchema } from '../../../services/auth/supabaseAuth';
import { loginErrorKey, signupErrorKey } from '../../../services/auth/errors';
import { AppButton } from '../../../shared/components/AppButton';
import { BrandFullLogo } from '../../../shared/components/Brand';
import { InfoNote } from '../../../shared/components/InfoNote';
import { LanguageToggle } from '../../../shared/components/LanguageToggle';
import { tokens } from '../../../shared/theme/tokens';
import { type AuthMode, useAuth } from '../authContext';

type FieldErrors = Partial<Record<'name' | 'email' | 'password' | 'confirmPassword' | 'nic', string>>;
type InputHandle = ComponentRef<typeof TextInput> & TextInputInstance;

// Supabase allows one confirmation email per address per minute.
export const RESEND_WAIT_SECONDS = 60;

const notConfirmed = (error: unknown) => error instanceof ApiError && error.kind === 'email-not-confirmed';
// Service errors carry an auth.errors.* key; anything else gets the generic message.
const codeErrorKey = (error: unknown) =>
  error instanceof ApiError && error.message.startsWith('auth.errors.') ? error.message : 'auth.errors.generic';

// Real signup creates the account via FastAPI, then logs in directly with Supabase.
// An unconfirmed email (after signup, or a later login) leads to the code step.
export function AuthScreen() {
  const { t } = useTranslation('account');
  const { t: tc } = useTranslation();
  const { logIn, signUp, verifyEmail, resendEmailCode, error: restorationError } = useAuth();
  // The address waiting for its confirmation code; null shows the normal form.
  const [confirmEmail, setConfirmEmail] = useState<string | null>(null);
  const [code, setCode] = useState('');
  const [codeError, setCodeError] = useState<string | undefined>();
  const [codeSent, setCodeSent] = useState(false);
  const [resendWait, setResendWait] = useState(0);
  const [mode, setMode] = useState<AuthMode>('login');
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [nic, setNic] = useState('');
  const [registered, setRegistered] = useState(false);
  const [loginAfterSignup, setLoginAfterSignup] = useState(false);
  const [errors, setErrors] = useState<FieldErrors>({});
  const [formError, setFormError] = useState<string | undefined>();
  const [pending, setPending] = useState(false);
  const mounted = useRef(false);
  const busy = useRef(false);
  const emailRef = useRef<InputHandle>(null);
  const passwordRef = useRef<InputHandle>(null);
  const confirmPasswordRef = useRef<InputHandle>(null);
  const nicRef = useRef<InputHandle>(null);

  const clearSensitiveInputs = useCallback(() => {
    setPassword(''); setConfirmPassword(''); setNic('');
  }, []);

  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; clearSensitiveInputs(); };
  }, [clearSensitiveInputs]);

  useEffect(() => {
    if (resendWait <= 0) return undefined;
    const timer = setTimeout(() => { setResendWait((seconds) => seconds - 1); }, 1000);
    return () => { clearTimeout(timer); };
  }, [resendWait]);

  const startConfirmation = (address: string, justSent: boolean) => {
    setConfirmEmail(address);
    setEmail(address);
    setCode('');
    setCodeError(undefined);
    setFormError(undefined);
    setRegistered(false);
    setLoginAfterSignup(false);
    setCodeSent(justSent);
    // Signup has just sent a code, so wait before offering another.
    setResendWait(justSent ? RESEND_WAIT_SECONDS : 0);
    clearSensitiveInputs();
  };

  const switchMode = (next: AuthMode) => {
    setMode(next);
    setErrors({});
    setFormError(undefined);
    setRegistered(false);
    setLoginAfterSignup(false);
    setConfirmEmail(null);
    setCode('');
    setCodeError(undefined);
    setCodeSent(false);
    clearSensitiveInputs();
  };

  const confirm = async () => {
    if (busy.current || !confirmEmail) return;
    setCodeError(undefined);
    if (!verifyEmailSchema.safeParse({ email: confirmEmail, code }).success) {
      setCodeError(t('auth.errors.code'));
      return;
    }
    busy.current = true;
    setPending(true);
    try {
      await verifyEmail({ email: confirmEmail, code });
      // Success is reflected by the auth provider and the root navigator.
    } catch (error) {
      if (mounted.current) setCodeError(t(codeErrorKey(error)));
    } finally {
      busy.current = false;
      if (mounted.current) setPending(false);
    }
  };

  const resend = async () => {
    if (busy.current || !confirmEmail || resendWait > 0) return;
    setCodeError(undefined);
    setCodeSent(false);
    busy.current = true;
    setPending(true);
    try {
      await resendEmailCode(confirmEmail);
      if (!mounted.current) return;
      setCodeSent(true);
      setResendWait(RESEND_WAIT_SECONDS);
    } catch (error) {
      if (!mounted.current) return;
      setCodeError(t(codeErrorKey(error)));
      if (error instanceof ApiError && error.kind === 'rate-limit') setResendWait(RESEND_WAIT_SECONDS);
    } finally {
      busy.current = false;
      if (mounted.current) setPending(false);
    }
  };

  const submit = async () => {
    if (busy.current) return;
    setFormError(undefined);
    setLoginAfterSignup(false);
    const signupValues = { name, email, password, confirmPassword, nic };
    const parsed = mode === 'signup'
      ? registrationSchema.safeParse(signupValues)
      : loginSchema.safeParse({ email, password });
    if (!parsed.success) {
      const next: FieldErrors = {};
      for (const issue of parsed.error.issues) {
        const field = issue.path[0];
        if (field === 'name' || field === 'email' || field === 'password' || field === 'confirmPassword' || field === 'nic') {
          const key = field === 'confirmPassword' ? 'auth.errors.passwordMismatch'
            : field === 'password' && mode === 'login' ? 'auth.errors.passwordRequired' : `auth.errors.${field}`;
          next[field] ??= t(key);
        }
      }
      setErrors(next);
      if (Object.keys(next).length === 0) setFormError(t('auth.errors.validation'));
      return;
    }
    setErrors({});
    busy.current = true;
    setPending(true);
    try {
      if (mode === 'signup') {
        const values = registrationSchema.parse(signupValues);
        await signUp(values);
        clearSensitiveInputs();
        if (!mounted.current) return;
        setRegistered(true);
        try {
          await logIn({ email: values.email, password: values.password });
        } catch (error) {
          if (!mounted.current) return;
          // The backend has just emailed a confirmation code.
          if (notConfirmed(error)) startConfirmation(values.email, true);
          else { setMode('login'); setEmail(values.email); setRegistered(false); setLoginAfterSignup(true); }
        }
      } else {
        await logIn(loginSchema.parse({ email, password }));
        clearSensitiveInputs();
      }
      // A successful login is reflected by the auth provider and existing root navigator.
    } catch (error) {
      if (!mounted.current) return;
      // A returning user who never confirmed: the earlier code may have expired.
      if (mode === 'login' && notConfirmed(error)) { startConfirmation(email.trim(), false); return; }
      setFormError(t(mode === 'signup' ? signupErrorKey(error) : loginErrorKey(error)));
    } finally {
      busy.current = false;
      if (mounted.current) setPending(false);
    }
  };

  const inputProps = {
    mode: 'outlined' as const,
    outlineColor: tokens.colors.textSecondary,
    activeOutlineColor: tokens.colors.navy,
    style: styles.input,
    disabled: pending,
  };

  return (
    <SafeAreaView style={styles.safeArea} edges={['top', 'left', 'right', 'bottom']}>
      <KeyboardAvoidingView style={styles.flex} behavior={Platform.OS === 'ios' ? 'padding' : Platform.OS === 'android' ? 'height' : undefined}>
        <ScrollView contentContainerStyle={styles.content} keyboardShouldPersistTaps="handled" keyboardDismissMode="on-drag">
          <View style={styles.topBar}>
            <LanguageToggle />
          </View>

          <View style={styles.logo}>
            <BrandFullLogo name={tc('appName')} width={140} />
          </View>

          <SegmentedButtons
            value={mode}
            onValueChange={(value) => { switchMode(value as AuthMode); }}
            buttons={[
              { value: 'login', label: t('auth.loginTab'), style: styles.segment, accessibilityLabel: t('auth.loginTab'), disabled: pending },
              { value: 'signup', label: t('auth.signupTab'), style: styles.segment, accessibilityLabel: t('auth.signupTab'), disabled: pending },
            ]}
          />

          <View style={styles.heading}>
            <Text variant="headlineMedium" style={styles.title} accessibilityRole="header">
              {confirmEmail ? t('auth.confirmTitle') : mode === 'signup' ? t('auth.signupTitle') : t('auth.loginTitle')}
            </Text>
            <Text variant="bodyLarge" style={styles.subtitle}>
              {confirmEmail ? t('auth.confirmSubtitle', { email: confirmEmail })
                : mode === 'signup' ? t('auth.signupSubtitle') : t('auth.loginSubtitle')}
            </Text>
          </View>

          {confirmEmail ? (
            <View style={styles.form}>
              {codeSent ? <InfoNote icon="email-check-outline" text={t('auth.codeSent')} /> : null}
              <View>
                <TextInput
                  {...inputProps}
                  label={t('auth.code')}
                  accessibilityLabel={t('auth.code')}
                  value={code}
                  onChangeText={setCode}
                  error={Boolean(codeError)}
                  keyboardType="number-pad"
                  maxLength={12}
                  autoComplete={Platform.OS === 'android' ? 'sms-otp' : 'one-time-code'}
                  textContentType="oneTimeCode"
                  importantForAutofill="yes"
                  autoCorrect={false}
                  spellCheck={false}
                  returnKeyType="done"
                  submitBehavior="blurAndSubmit"
                  onSubmitEditing={() => { void confirm(); }}
                />
                <HelperText type={codeError ? 'error' : 'info'} visible>
                  {codeError ?? t('auth.codeHint')}
                </HelperText>
              </View>
              <AppButton mode="contained" loading={pending} disabled={pending} onPress={() => { void confirm(); }}>
                {t('auth.confirmSubmit')}
              </AppButton>
              <AppButton mode="text" disabled={pending || resendWait > 0} onPress={() => { void resend(); }}>
                {resendWait > 0 ? t('auth.resendIn', { seconds: resendWait }) : t('auth.resend')}
              </AppButton>
              <AppButton mode="text" disabled={pending} onPress={() => { switchMode('login'); }}>
                {t('auth.backToLogin')}
              </AppButton>
            </View>
          ) : (
          <View style={styles.form}>
            {registered ? <InfoNote icon="check-circle-outline" text={t('auth.registered')} /> : null}
            {loginAfterSignup ? <InfoNote text={t('auth.loginAfterSignup')} /> : null}
            {restorationError ? <InfoNote tone="error" text={t(restorationError.kind === 'forbidden' ? 'auth.errors.role' : restorationError.kind === 'configuration' ? 'auth.errors.configuration' : 'auth.errors.restore')} /> : null}
            {mode === 'signup' ? (
              <View>
                <TextInput
                  {...inputProps}
                  label={t('auth.name')}
                  accessibilityLabel={t('auth.name')}
                  value={name}
                  onChangeText={setName}
                  error={Boolean(errors.name)}
                  autoComplete="name"
                  textContentType="name"
                  returnKeyType="next"
                  submitBehavior="submit"
                  onSubmitEditing={() => { emailRef.current?.focus(); }}
                />
                {errors.name ? <HelperText type="error" visible>{errors.name}</HelperText> : null}
              </View>
            ) : null}
            <View>
              <TextInput
                {...inputProps}
                ref={emailRef}
                label={t('auth.email')}
                accessibilityLabel={t('auth.email')}
                value={email}
                onChangeText={setEmail}
                error={Boolean(errors.email)}
                keyboardType="email-address"
                autoCapitalize="none"
                autoCorrect={false}
                autoComplete="email"
                textContentType="emailAddress"
                returnKeyType="next"
                submitBehavior="submit"
                onSubmitEditing={() => { passwordRef.current?.focus(); }}
              />
              <HelperText type="error" visible={Boolean(errors.email)}>{errors.email}</HelperText>
            </View>
            <View>
              <TextInput
                {...inputProps}
                ref={passwordRef}
                label={t('auth.password')}
                accessibilityLabel={t('auth.password')}
                value={password}
                onChangeText={setPassword}
                error={Boolean(errors.password)}
                secureTextEntry
                autoCapitalize="none"
                autoCorrect={false}
                spellCheck={false}
                autoComplete={mode === 'signup' ? 'new-password' : 'current-password'}
                textContentType={mode === 'signup' ? 'newPassword' : 'password'}
                returnKeyType={mode === 'signup' ? 'next' : 'done'}
                submitBehavior={mode === 'signup' ? 'submit' : 'blurAndSubmit'}
                onSubmitEditing={() => { if (mode === 'signup') confirmPasswordRef.current?.focus(); else void submit(); }}
              />
              <HelperText type={errors.password ? 'error' : 'info'} visible={Boolean(errors.password) || mode === 'signup'}>
                {errors.password ?? t('auth.passwordHint')}
              </HelperText>
            </View>

            {mode === 'signup' ? (
              <>
                <View>
                  <TextInput {...inputProps} ref={confirmPasswordRef}
                    label={t('auth.confirmPassword')} accessibilityLabel={t('auth.confirmPassword')}
                    value={confirmPassword} onChangeText={setConfirmPassword} error={Boolean(errors.confirmPassword)}
                    secureTextEntry autoCapitalize="none" autoComplete="new-password" textContentType="newPassword"
                    autoCorrect={false} spellCheck={false} returnKeyType="next" submitBehavior="submit"
                    onSubmitEditing={() => { nicRef.current?.focus(); }} />
                  <HelperText type="error" visible={Boolean(errors.confirmPassword)}>{errors.confirmPassword}</HelperText>
                </View>
                <View>
                  <TextInput {...inputProps} ref={nicRef} label={t('auth.nic')} accessibilityLabel={t('auth.nic')}
                    value={nic} onChangeText={setNic} error={Boolean(errors.nic)}
                    autoCapitalize="characters" autoComplete="off" importantForAutofill="no"
                    autoCorrect={false} spellCheck={false} returnKeyType="done" submitBehavior="blurAndSubmit"
                    onSubmitEditing={() => { void submit(); }} />
                  <HelperText type="error" visible={Boolean(errors.nic)}>{errors.nic}</HelperText>
                </View>
              </>
            ) : null}

            {formError ? <InfoNote tone="error" icon="alert-circle-outline" text={formError} /> : null}

            <AppButton mode="contained" loading={pending} disabled={pending} onPress={() => { void submit(); }}>
              {mode === 'signup' ? t('auth.signupSubmit') : t('auth.loginSubmit')}
            </AppButton>
          </View>
          )}

        </ScrollView>
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  flex: { flex: 1 },
  safeArea: { flex: 1, backgroundColor: tokens.colors.screenBackground },
  content: { flexGrow: 1, padding: tokens.spacing.lg, gap: tokens.spacing.lg },
  topBar: { alignItems: 'flex-end' },
  logo: { alignItems: 'center' },
  segment: { minHeight: tokens.touchTarget, justifyContent: 'center' },
  heading: { gap: tokens.spacing.sm },
  title: { color: tokens.colors.navy },
  subtitle: { color: tokens.colors.textSecondary },
  form: { gap: tokens.spacing.xs },
  input: { backgroundColor: tokens.colors.surface },
});
