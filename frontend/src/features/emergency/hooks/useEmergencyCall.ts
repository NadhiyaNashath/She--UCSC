import { useCallback, useEffect, useRef } from 'react';
import { Linking } from 'react-native';

import { ApiError } from '../../../services/api/ApiError';
import { getSosCallTarget } from '../../../services/api/sos';
import { getSupabaseAccessToken } from '../../../services/auth/accessToken';

// Only explicit Call presses use this hook. The device controls call confirmation and placement.
export function useEmergencyCall(userId: string | undefined) {
  const pending = useRef<AbortController | null>(null);
  useEffect(() => () => { pending.current?.abort(); }, [userId]);

  return useCallback(async (contactId: string) => {
    if (!userId) throw new ApiError('unauthorized', 'Please log in to call a saved contact.', 401);
    pending.current?.abort();
    const request = new AbortController();
    pending.current = request;
    try {
      const target = await getSosCallTarget(contactId, { userId, signal: request.signal });
      // Account changes and screen exits must not open a delayed call for the previous user.
      await getSupabaseAccessToken(userId);
      if (request.signal.aborted) throw new ApiError('cancelled', 'The call was cancelled.');
      await Linking.openURL(`tel:${target.phone}`);
    } finally {
      if (pending.current === request) pending.current = null;
    }
  }, [userId]);
}
