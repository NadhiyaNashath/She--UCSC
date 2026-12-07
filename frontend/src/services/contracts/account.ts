import { z } from 'zod';

// App-facing account contracts. Fake authentication exists only under src/test.

// Confirmed by FastAPI's slot range 0..4 and the emergency-contact SQL allocation function.
export const MAX_CONTACTS = 5;

export const contactRelationships = ['family', 'friend', 'partner', 'other'] as const;
export type ContactRelationship = (typeof contactRelationships)[number];

export const userSchema = z.object({
  id: z.string(),
  name: z.string(),
  email: z.string(),
});
export type User = z.infer<typeof userSchema>;

// Phones are stored normalised as +94 followed by the nine-digit Sri Lankan number.
export const normalisedPhoneSchema = z.string().regex(/^\+94[1-9]\d{8}$/);

export const contactInputSchema = z.object({
  name: z.string().trim().min(1).max(60),
  phone: normalisedPhoneSchema,
  relationship: z.enum(contactRelationships).optional(),
});
export type ContactInput = z.infer<typeof contactInputSchema>;

export const emergencyContactSchema = contactInputSchema.extend({ id: z.string() });
export type EmergencyContact = z.infer<typeof emergencyContactSchema>;

export const logInInputSchema = z.object({
  email: z.email(),
  password: z.string().min(1),
});
export type LogInInput = z.infer<typeof logInInputSchema>;

// Convenience checks only. NIC eligibility and duplicate prevention belong to the backend.
export const registrationSchema = z.object({
  name: z.string().trim().refine((value) => Array.from(value).length <= 60).optional()
    .transform((value) => value || undefined),
  email: z.string().trim().min(3).max(254).regex(/^[^\s@]+@[^\s@.]+(?:\.[^\s@.]+)+$/),
  password: z.string().refine((value) => {
    const length = Array.from(value).length;
    return length >= 8 && length <= 72 && /[A-Za-z]/.test(value) && /[0-9]/.test(value);
  }),
  confirmPassword: z.string(),
  nic: z.string().transform((value) => value.replace(/\s+/g, '').toUpperCase())
    .pipe(z.string().regex(/^(?:[0-9]{9}[VX]|[0-9]{12})$/)),
}).superRefine((value, context) => {
  if (value.password !== value.confirmPassword) {
    context.addIssue({ code: 'custom', path: ['confirmPassword'], message: 'auth.errors.passwordMismatch' });
  }
});
export type RegistrationInput = z.infer<typeof registrationSchema>;

export const signupResponseSchema = z.object({
  id: z.string().min(1), email: z.email(), email_confirmation_required: z.boolean().optional(),
});

// The code from the "Confirm your email" message. Supabase codes are 6 digits by default;
// the project setting allows up to 10, so accept that range. Spaces are ignored.
export const verifyEmailSchema = z.object({
  email: registrationSchema.shape.email,
  code: z.string().transform((value) => value.replace(/\s+/g, '')).pipe(z.string().regex(/^[0-9]{6,10}$/)),
});
export type VerifyEmailInput = z.input<typeof verifyEmailSchema>;

export interface AuthService {
  // Resolves to the signed-in user, or null when there is no session.
  getSession(): Promise<User | null>;
  signUp(input: RegistrationInput): Promise<null>;
  logIn(input: LogInInput): Promise<User>;
  // Confirms a new account with the emailed code and signs it in.
  verifyEmail(input: VerifyEmailInput): Promise<User>;
  // Sends a new confirmation code to an unconfirmed account.
  resendEmailCode(email: string): Promise<void>;
  logOut(): Promise<void>;
  subscribe?(listener: (user: User | null, error?: Error) => void): () => void;
}

// Contacts belong to the signed-in user. The first contact is the primary one that SOS calls.
// The client never sends a user id: who the caller is comes from the session.
export interface ContactService {
  list(context?: ContactRequestContext): Promise<EmergencyContact[]>;
  add(input: ContactInput, context?: ContactRequestContext): Promise<EmergencyContact>;
  update(id: string, input: ContactInput, context?: ContactRequestContext): Promise<EmergencyContact>;
  remove(id: string, context?: ContactRequestContext): Promise<void>;
  makePrimary(id: string, context?: ContactRequestContext): Promise<void>;
}

// Local request ownership/cancellation only. These fields are never sent to the backend.
export interface ContactRequestContext {
  userId?: string;
  signal?: AbortSignal;
}
