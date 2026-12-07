import { z } from 'zod';

import { ApiError } from '../../services/api/ApiError';
import type { AuthService, ContactService, User } from '../../services/contracts';
import { emergencyContactSchema, MAX_CONTACTS, userSchema } from '../../services/contracts/account';
import { newId, readJson, removeKey, writeJson } from './store';

// SecureStore keys may only contain letters, digits, ".", "-" and "_".
const accountsKey = 'safestep.test.accounts';
const sessionKey = 'safestep.test.session';
const contactsKey = (userId: string) => `safestep.test.contacts.${userId}`;

const accountsSchema = z.array(userSchema);
const sessionSchema = z.object({ userId: z.string() });
const contactsSchema = z.array(emergencyContactSchema);

const wait = () => Promise.resolve();

async function accounts(): Promise<User[]> {
  const parsed = accountsSchema.safeParse(await readJson(accountsKey));
  return parsed.success ? parsed.data : [];
}

async function currentUser(): Promise<User | null> {
  const session = sessionSchema.safeParse(await readJson(sessionKey));
  if (!session.success) return null;
  return (await accounts()).find((account) => account.id === session.data.userId) ?? null;
}

async function requireUser(): Promise<User> {
  const user = await currentUser();
  if (!user) throw new ApiError('unauthorized', 'You need to be logged in.');
  return user;
}

async function readContacts(userId: string) {
  const parsed = contactsSchema.safeParse(await readJson(contactsKey(userId)));
  return parsed.success ? parsed.data : [];
}

// Test-only fake. Passwords/NICs are never persisted; app code must not import this.
export const fakeAuth: AuthService = {
  async getSession() {
    await wait();
    return currentUser();
  },
  async signUp({ name, email }) {
    await wait();
    const normalised = email.trim().toLowerCase();
    if ((await accounts()).some((account) => account.email === normalised)) {
      throw new ApiError('conflict', 'An account with this email already exists.');
    }
    const user: User = { id: newId(), name: name?.trim() || normalised, email: normalised };
    await writeJson(accountsKey, [...(await accounts()), user]);
    return null;
  },
  async logIn({ email }) {
    await wait();
    const normalised = email.trim().toLowerCase();
    const user = (await accounts()).find((account) => account.email === normalised);
    if (!user) throw new ApiError('unauthorized', 'auth.errors.credentials');
    await writeJson(sessionKey, { userId: user.id });
    return user;
  },
  // Fake accounts are created confirmed; any code signs in an existing account.
  async verifyEmail({ email }) {
    return fakeAuth.logIn({ email, password: 'unused' });
  },
  async resendEmailCode() {
    await wait();
  },
  async logOut() {
    await wait();
    await removeKey(sessionKey);
  },
};

export const fakeContacts: ContactService = {
  async list() {
    await wait();
    return readContacts((await requireUser()).id);
  },
  async add(input) {
    await wait();
    const user = await requireUser();
    const contacts = await readContacts(user.id);
    if (contacts.length >= MAX_CONTACTS) throw new ApiError('limit', `At most ${MAX_CONTACTS} contacts.`);
    const contact = { ...input, id: newId() };
    await writeJson(contactsKey(user.id), [...contacts, contact]);
    return contact;
  },
  async update(id, input) {
    await wait();
    const user = await requireUser();
    const contacts = await readContacts(user.id);
    if (!contacts.some((contact) => contact.id === id)) throw new ApiError('not-found', 'No such contact.');
    const updated = { ...input, id };
    await writeJson(contactsKey(user.id), contacts.map((contact) => (contact.id === id ? updated : contact)));
    return updated;
  },
  async remove(id) {
    await wait();
    const user = await requireUser();
    await writeJson(contactsKey(user.id), (await readContacts(user.id)).filter((contact) => contact.id !== id));
  },
  async makePrimary(id) {
    await wait();
    const user = await requireUser();
    const contacts = await readContacts(user.id);
    const chosen = contacts.find((contact) => contact.id === id);
    if (!chosen) throw new ApiError('not-found', 'No such contact.');
    await writeJson(contactsKey(user.id), [chosen, ...contacts.filter((contact) => contact.id !== id)]);
  },
};
