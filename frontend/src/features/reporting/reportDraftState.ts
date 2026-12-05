import { randomUUID } from 'expo-crypto';

import type { ConsentNoticeLocale, PreparationResponse, StreetLighting } from '../../services/contracts/reporting';

export type DraftInputMethod = 'text' | 'voice';
export type DraftSubject = 'me' | 'someone_else';
export type DraftTimePeriod = 'morning' | 'afternoon' | 'evening' | 'night' | 'late_night' | 'unknown';
export type DraftConsentChoice = 'anonymous' | 'share_identity';
export type DraftConsentNoticeLocale = 'en' | 'si' | 'ta';
export type DraftLocationChoice =
  | { kind: 'district'; districtId: string }
  | { kind: 'approximate'; latitude: number; longitude: number }
  | { kind: 'coarse_point' };
export type CreateAttemptStatus = 'none' | 'pending' | 'uncertain' | 'ruled_out';

export interface DraftPreparedResult {
  integrityContext?: PreparationResponse['integrity_context'];
  redactedText: string;
  englishText: string;
  language: PreparationResponse['language'];
  translationStatus: PreparationResponse['translation_status'];
  preparationId: string;
  expiresAt: string;
  demo: boolean;
}

export interface ReportingReceiptSummary {
  reportId: string;
  referenceCode: string;
  receivedAt: string;
  status: 'received' | 'withdrawn';
  consentChoice: DraftConsentChoice;
  consentNoticeVersion: string;
  consentNoticeLocale: DraftConsentNoticeLocale;
  consentNotice: ConsentNoticeLocale;
  demo: boolean;
}

export interface ReportingDraft {
  followUpPeriod?: Exclude<DraftTimePeriod, 'unknown'>;
  streetLighting?: StreetLighting;
  draftId: string;
  operationId: string;
  idempotencyKey?: string;
  sourceRevision: number;
  confirmedText: string;
  inputMethod: DraftInputMethod;
  // Only for voice input: ties the prepare request to its transcription. Never stored on the device.
  transcriptionId?: string;
  subject?: DraftSubject;
  timePeriod: DraftTimePeriod;
  date?: string;
  clockTime?: string;
  location?: DraftLocationChoice;
  consentChoice: DraftConsentChoice;
  consentNoticeVersion?: string;
  consentNoticeLocale?: DraftConsentNoticeLocale;
  consentNotice?: ConsentNoticeLocale;
  preparedResult?: DraftPreparedResult;
  createAttemptStatus: CreateAttemptStatus;
}

export type ReportingDraftEdit = Partial<Pick<
  ReportingDraft,
  | 'operationId' | 'confirmedText' | 'inputMethod' | 'transcriptionId' | 'subject' | 'timePeriod' | 'date' | 'clockTime' | 'location'
  | 'consentChoice' | 'consentNoticeVersion' | 'consentNoticeLocale' | 'consentNotice'
  | 'followUpPeriod' | 'streetLighting'
>>;

export type ReportDraftErrorCode =
  | 'draft_not_owned'
  | 'create_outcome_unresolved'
  | 'prepared_result_required'
  | 'prepared_result_expired'
  | 'subject_required'
  | 'stale_preparation'
  | 'idempotency_key_mismatch'
  | 'revision_limit';

export class ReportDraftError extends Error {
  constructor(public readonly code: ReportDraftErrorCode) {
    super(code);
    this.name = 'ReportDraftError';
  }
}

export function createDeviceUuid(): string {
  return randomUUID();
}

export function createEmptyReportingDraft(uuidFactory: () => string = createDeviceUuid): ReportingDraft {
  return {
    draftId: uuidFactory(),
    operationId: uuidFactory(),
    sourceRevision: 1,
    confirmedText: '',
    inputMethod: 'text',
    subject: undefined,
    timePeriod: 'unknown',
    location: undefined,
    consentChoice: 'anonymous',
    consentNoticeVersion: undefined,
    consentNoticeLocale: undefined,
    consentNotice: undefined,
    preparedResult: undefined,
    idempotencyKey: undefined,
    createAttemptStatus: 'none',
  };
}

function equalLocation(left: DraftLocationChoice | undefined, right: DraftLocationChoice | undefined): boolean {
  if (left === right) return true;
  if (!left || !right || left.kind !== right.kind) return false;
  if (left.kind === 'district' && right.kind === 'district') return left.districtId === right.districtId;
  if (left.kind === 'approximate' && right.kind === 'approximate') {
    return left.latitude === right.latitude && left.longitude === right.longitude;
  }
  return left.kind === 'coarse_point' && right.kind === 'coarse_point';
}

function fieldChanged<K extends keyof ReportingDraftEdit>(
  draft: ReportingDraft,
  patch: ReportingDraftEdit,
  key: K,
): boolean {
  if (!Object.hasOwn(patch, key)) return false;
  if (key === 'location') return !equalLocation(draft.location, patch.location);
  return !Object.is(draft[key], patch[key]);
}

export function editReportingDraft(
  draft: ReportingDraft,
  patch: ReportingDraftEdit,
  uuidFactory: () => string = createDeviceUuid,
): ReportingDraft {
  const changedKeys = (Object.keys(patch) as Array<keyof ReportingDraftEdit>)
    .filter((key) => fieldChanged(draft, patch, key));
  if (changedKeys.length === 0) return draft;

  if (draft.createAttemptStatus === 'pending'
    || (draft.createAttemptStatus === 'uncertain' && changedKeys.some((key) => key !== 'operationId'))) {
    throw new ReportDraftError('create_outcome_unresolved');
  }

  const prepareAffectingEdit = changedKeys.some((key) =>
    key === 'confirmedText' || key === 'inputMethod' || key === 'transcriptionId' || key === 'timePeriod'
    || key === 'date' || key === 'clockTime' || key === 'location',
  );
  if (prepareAffectingEdit && draft.sourceRevision >= 2_147_483_647) {
    throw new ReportDraftError('revision_limit');
  }

  const payloadChangedAfterRuledOut = draft.createAttemptStatus === 'ruled_out'
    && changedKeys.some((key) => key !== 'operationId' && key !== 'consentNotice');
  const inputMethod = patch.inputMethod ?? draft.inputMethod;
  return {
    ...draft,
    ...patch,
    // A transcription id belongs to voice input only; typed text never carries one.
    transcriptionId: inputMethod === 'voice'
      ? (Object.hasOwn(patch, 'transcriptionId') ? patch.transcriptionId : draft.transcriptionId)
      : undefined,
    ...(changedKeys.some((key) => key === 'confirmedText' || key === 'inputMethod')
      ? { followUpPeriod: undefined, streetLighting: undefined } : {}),
    ...(prepareAffectingEdit ? {
      operationId: uuidFactory(),
      sourceRevision: draft.sourceRevision + 1,
      preparedResult: undefined,
    } : {}),
    ...(payloadChangedAfterRuledOut ? {
      idempotencyKey: undefined,
      createAttemptStatus: 'none' as const,
    } : {}),
  };
}

function isExpired(expiresAt: string, now: number): boolean {
  const expiry = Date.parse(expiresAt);
  return !Number.isFinite(expiry) || expiry <= now;
}

export function getUsablePreparedResult(
  draft: ReportingDraft,
  now: number = Date.now(),
): DraftPreparedResult | undefined {
  const prepared = draft.preparedResult;
  return prepared && !isExpired(prepared.expiresAt, now) ? prepared : undefined;
}

export function setPreparedResult(
  draft: ReportingDraft,
  response: PreparationResponse,
  now: number = Date.now(),
  demo = false,
): ReportingDraft {
  if (draft.createAttemptStatus === 'pending') {
    throw new ReportDraftError('create_outcome_unresolved');
  }
  if (response.draft_id !== draft.draftId || response.source_revision !== draft.sourceRevision) {
    throw new ReportDraftError('stale_preparation');
  }
  if (isExpired(response.expires_at, now)) throw new ReportDraftError('prepared_result_expired');

  let location: DraftLocationChoice | undefined;
  if (response.location_kind === 'district' && response.location?.kind === 'district') {
    location = { kind: 'district', districtId: response.location.district_id };
  } else if (response.location_kind === 'coarse_point' && response.location?.kind === 'coarse_point') {
    location = { kind: 'coarse_point' };
  }

  return {
    ...draft,
    location,
    preparedResult: {
      integrityContext: response.integrity_context,
      redactedText: response.redacted_source_text,
      englishText: response.english_text,
      language: response.language,
      translationStatus: response.translation_status,
      preparationId: response.preparation_id,
      expiresAt: response.expires_at,
      demo,
    },
  };
}

export function beginCreateAttempt(
  draft: ReportingDraft,
  now: number = Date.now(),
  uuidFactory: () => string = createDeviceUuid,
): { draft: ReportingDraft; idempotencyKey: string } {
  if (!draft.subject) throw new ReportDraftError('subject_required');
  if (!draft.preparedResult) throw new ReportDraftError('prepared_result_required');
  if (isExpired(draft.preparedResult.expiresAt, now)) throw new ReportDraftError('prepared_result_expired');

  const idempotencyKey = draft.idempotencyKey ?? uuidFactory();
  return {
    draft: { ...draft, idempotencyKey, createAttemptStatus: 'pending' },
    idempotencyKey,
  };
}

export function markCreateOutcomeUncertain(draft: ReportingDraft, idempotencyKey: string): ReportingDraft {
  if (draft.idempotencyKey !== idempotencyKey
    || (draft.createAttemptStatus !== 'pending' && draft.createAttemptStatus !== 'uncertain')) {
    throw new ReportDraftError('idempotency_key_mismatch');
  }
  return { ...draft, createAttemptStatus: 'uncertain' };
}

export function markCreateOutcomeRuledOut(draft: ReportingDraft, idempotencyKey: string): ReportingDraft {
  if (draft.idempotencyKey !== idempotencyKey
    || (draft.createAttemptStatus !== 'pending' && draft.createAttemptStatus !== 'uncertain'
      && draft.createAttemptStatus !== 'ruled_out')) {
    throw new ReportDraftError('idempotency_key_mismatch');
  }
  return { ...draft, createAttemptStatus: 'ruled_out' };
}
