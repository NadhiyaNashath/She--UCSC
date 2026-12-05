import { requestRecordingPermissionsAsync, setAudioModeAsync, useAudioStream, type AudioStreamBuffer } from 'expo-audio';
import { useCallback, useEffect, useRef, useState } from 'react';
import { AppState } from 'react-native';

import { TRANSCRIPTION_MAX_SECONDS } from '../../../services/contracts/reporting';

// The backend takes 8-48 kHz, 16-bit, mono PCM: at most 55 seconds and 10,000,000 bytes.
const REQUESTED_SAMPLE_RATE = 16_000;
const MAX_BYTES = 10_000_000;

export type CaptureStatus = 'idle' | 'starting' | 'recording' | 'denied' | 'failed';
export type CaptureStopReason = 'limit' | 'interrupted';

export interface CapturedAudio {
  pcm: ArrayBuffer;
  sampleRateHz: number;
}

/** Overwrites a recording so no copy of the audio outlives its single upload. */
export function wipeAudio(audio: CapturedAudio | undefined) {
  if (audio) new Uint8Array(audio.pcm).fill(0);
}

/**
 * Microphone capture that keeps audio in memory only.
 *
 * Never use the stream's file recording: the reporting contract forbids audio on disk.
 * Buffers are wiped when capture is discarded, when the app leaves the foreground and on unmount.
 */
export function useVoiceCapture(onAutoStop: (reason: CaptureStopReason) => void) {
  const chunks = useRef<Uint8Array[]>([]);
  const bytes = useRef(0);
  const format = useRef<{ sampleRate: number; channels: number } | undefined>(undefined);
  const invalid = useRef(false);
  const active = useRef(false);
  const onAutoStopRef = useRef(onAutoStop);
  const [status, setStatus] = useState<CaptureStatus>('idle');
  const [seconds, setSeconds] = useState(0);

  useEffect(() => { onAutoStopRef.current = onAutoStop; }, [onAutoStop]);

  const clear = useCallback(() => {
    for (const chunk of chunks.current) chunk.fill(0);
    chunks.current = [];
    bytes.current = 0;
    format.current = undefined;
    invalid.current = false;
    setSeconds(0);
  }, []);

  const onBuffer = (buffer: AudioStreamBuffer) => {
    if (!active.current) return;
    const current = format.current ?? { sampleRate: buffer.sampleRate, channels: buffer.channels };
    format.current = current;
    if (buffer.sampleRate !== current.sampleRate || buffer.channels !== current.channels
      || current.channels !== 1 || current.sampleRate < 8000 || current.sampleRate > 48000) {
      invalid.current = true;
    }
    const limit = Math.min(MAX_BYTES, TRANSCRIPTION_MAX_SECONDS * current.sampleRate * 2);
    // Copy, so the stream can reuse its own buffer; keep whole 16-bit samples only.
    const room = limit - bytes.current;
    const length = Math.min(buffer.data.byteLength, room) & ~1;
    if (length > 0) {
      chunks.current.push(new Uint8Array(buffer.data.slice(0, length)));
      bytes.current += length;
      setSeconds(Math.floor(bytes.current / (current.sampleRate * 2)));
    }
    if (bytes.current >= limit) onAutoStopRef.current('limit');
  };

  const { stream } = useAudioStream({ sampleRate: REQUESTED_SAMPLE_RATE, channels: 1, encoding: 'int16', onBuffer });

  const halt = useCallback(() => {
    if (!active.current) return;
    active.current = false;
    try { stream.stop(); } catch { /* Already stopped. */ }
    void setAudioModeAsync({ allowsRecording: false }).catch(() => undefined);
  }, [stream]);

  const start = useCallback(async (): Promise<CaptureStatus> => {
    clear();
    setStatus('starting');
    try {
      const permission = await requestRecordingPermissionsAsync();
      if (!permission.granted) {
        setStatus('denied');
        return 'denied';
      }
      await setAudioModeAsync({ allowsRecording: true, playsInSilentMode: true });
      active.current = true;
      await stream.start();
      setStatus('recording');
      return 'recording';
    } catch {
      halt();
      clear();
      setStatus('failed');
      return 'failed';
    }
  }, [clear, halt, stream]);

  /** Stops capture and hands over the joined recording; the hook keeps no copy. */
  const stop = useCallback((): CapturedAudio | undefined => {
    halt();
    setStatus('idle');
    const rate = format.current?.sampleRate;
    if (invalid.current || !rate || bytes.current === 0) {
      clear();
      return undefined;
    }
    const joined = new Uint8Array(bytes.current);
    let offset = 0;
    for (const chunk of chunks.current) {
      joined.set(chunk, offset);
      offset += chunk.byteLength;
    }
    clear();
    return { pcm: joined.buffer, sampleRateHz: rate };
  }, [clear, halt]);

  const discard = useCallback(() => {
    halt();
    clear();
    setStatus('idle');
  }, [clear, halt]);

  // Leaving the app ends the recording and drops the audio.
  useEffect(() => {
    const subscription = AppState.addEventListener('change', (state) => {
      if (state !== 'active' && active.current) {
        discard();
        onAutoStopRef.current('interrupted');
      }
    });
    return () => { subscription.remove(); };
  }, [discard]);

  useEffect(() => () => { halt(); clear(); }, [clear, halt]);

  return { status, seconds, start, stop, discard };
}
