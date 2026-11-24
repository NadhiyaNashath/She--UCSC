import { env, type AppEnvironment } from '../config/env';
import { apiServices } from './api';
import type { AppServices, ContactService } from './contracts';
import { mockDataServices } from './mocks';
import { supabaseAuth } from './auth/supabaseAuth';
import { ApiError } from './api/ApiError';

const unavailable = async (): Promise<never> => {
  throw new ApiError('not-implemented', 'Real accounts require API data mode for emergency contacts.');
};
const unavailableContacts: ContactService = { list: unavailable, add: unavailable, update: unavailable, remove: unavailable, makePrimary: unavailable };
const realMockServices: AppServices = { ...mockDataServices, auth: supabaseAuth, contacts: unavailableContacts };
const realApiServices: AppServices = { ...apiServices, auth: supabaseAuth };

export function selectServices(mode: AppEnvironment['dataMode']): AppServices {
  // DATA mode changes feature data only. Authentication is always real Supabase.
  return mode === 'mock' ? realMockServices : realApiServices;
}

export const services = selectServices(env.dataMode);
