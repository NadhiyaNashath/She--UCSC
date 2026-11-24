import { mockDataServices } from '../../services/mocks';
import { fakeAuth, fakeContacts } from './accounts';

export const testServices = { ...mockDataServices, auth: fakeAuth, contacts: fakeContacts };
