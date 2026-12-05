import { useMutation } from '@tanstack/react-query';
import { useLayoutEffect, useRef } from 'react';

import { services } from '../../../services';
import type { VoiceTranscriptionRequest } from '../../../services/contracts';
import { useAuth } from '../../account/authContext';
import { createReportSubmitter } from '../submitReport';

// Mutations never retry automatically: a timed-out submission may already have been accepted.
/** @deprecated Legacy submission path; reporting now uses the typed createReport service. */
export function useSubmitReport() {
  const { user } = useAuth();
  const owner = useRef(user?.id);
  useLayoutEffect(() => { owner.current = user?.id; }, [user?.id]);
  const submit = useRef(createReportSubmitter(services.reports.submitReport, () => owner.current));
  return useMutation({ mutationKey: ['report-submission', user?.id], mutationFn: submit.current, retry: false, gcTime: 0 });
}

// Never retried: each recording is uploaded once and then wiped.
export function useTranscribeVoice() {
  const { user } = useAuth();
  return useMutation({
    mutationKey: ['voice-transcription', user?.id],
    mutationFn: (request: VoiceTranscriptionRequest) => services.reports.transcribeVoice(request, user?.id ? { userId: user.id } : undefined),
    retry: false,
    gcTime: 0,
  });
}
