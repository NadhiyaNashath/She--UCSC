import {
  createContext,
  type PropsWithChildren,
  useCallback,
  useContext,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
} from 'react';

import type {
  ApproximateLocation,
  IncidentTime,
  LightingLevel,
  ReportReceipt,
  ReportSubmission,
} from '../../services/contracts';
import type { PreparationResponse } from '../../services/contracts/reporting';
import { useAuth } from '../account/authContext';
import {
  beginCreateAttempt as beginCreateAttemptForDraft,
  createEmptyReportingDraft,
  editReportingDraft,
  markCreateOutcomeRuledOut as markRuledOutForDraft,
  markCreateOutcomeUncertain as markUncertainForDraft,
  ReportDraftError,
  setPreparedResult as setPreparedResultForDraft,
  type ReportingDraft,
  type ReportingDraftEdit,
  type ReportingReceiptSummary,
} from './reportDraftState';

/** @deprecated Legacy screen model; use ReportingDraft from reportDraftState. */
export interface ReportDraft {
  description: string;
  inputMethod: 'typed' | 'voice';
  transcriptPending: boolean;
  incidentDate?: string;
  clockTime?: string;
  timePeriod?: IncidentTime;
  location?: ApproximateLocation;
  lighting?: LightingLevel;
}

const emptyLegacyDraft: ReportDraft = { description: '', inputMethod: 'typed', transcriptPending: false };

interface LegacyDraftFields {
  transcriptPending: boolean;
  timePeriodSelected: boolean;
  location?: ApproximateLocation;
  lighting?: LightingLevel;
}

interface OwnedDraftState {
  ownerId?: string;
  reportingDraft: ReportingDraft;
  legacy: LegacyDraftFields;
  receipt?: ReportReceipt;
  reportingReceipt?: ReportingReceiptSummary;
}

interface ReportingDraftContextValue {
  draft: ReportingDraft;
  reportingReceipt: ReportingReceiptSummary | undefined;
  getCurrentDraft: () => ReportingDraft | undefined;
  updateDraft: (patch: ReportingDraftEdit) => void;
  updateReportingReceipt: (patch: Partial<ReportingReceiptSummary>) => void;
  setPreparedResult: (response: PreparationResponse, now?: number, demo?: boolean) => void;
  beginCreateAttempt: (now?: number) => string;
  markCreateOutcomeUncertain: (idempotencyKey: string) => void;
  markCreateOutcomeRuledOut: (idempotencyKey: string) => void;
  clearAfterSuccessfulSubmit: (idempotencyKey: string) => void;
  completeSuccessfulSubmit: (idempotencyKey: string, receipt: ReportingReceiptSummary) => void;
  startOver: () => void;
}

interface LegacyDraftContextValue {
  draft: ReportDraft;
  update: (patch: Partial<ReportDraft>) => void;
  receipt: ReportReceipt | undefined;
  setReceipt: (receipt: ReportReceipt | undefined) => void;
  reset: () => void;
}

const ReportingDraftContext = createContext<ReportingDraftContextValue | undefined>(undefined);
const LegacyDraftContext = createContext<LegacyDraftContextValue | undefined>(undefined);

function createOwnedDraftState(ownerId?: string): OwnedDraftState {
  return {
    ownerId,
    reportingDraft: createEmptyReportingDraft(),
    legacy: { transcriptPending: false, timePeriodSelected: false },
  };
}

function legacyTimePeriod(value: IncidentTime | undefined): ReportingDraftEdit['timePeriod'] {
  return value === undefined || value === 'not_sure' ? 'unknown' : value;
}

function draftLocation(value: ApproximateLocation | undefined): ReportingDraftEdit['location'] {
  if (!value) return undefined;
  if (value.source === 'district' && value.districtId) {
    return { kind: 'district', districtId: value.districtId };
  }
  return { kind: 'approximate', latitude: value.latitude, longitude: value.longitude };
}

function legacyDraftView(state: OwnedDraftState): ReportDraft {
  const { reportingDraft, legacy } = state;
  const inputMethod = reportingDraft.inputMethod === 'voice' ? 'voice' : 'typed';
  return {
    ...emptyLegacyDraft,
    description: reportingDraft.confirmedText,
    inputMethod,
    transcriptPending: legacy.transcriptPending,
    incidentDate: reportingDraft.date,
    clockTime: reportingDraft.clockTime,
    timePeriod: reportingDraft.timePeriod === 'unknown'
      ? (legacy.timePeriodSelected ? 'not_sure' : undefined)
      : reportingDraft.timePeriod,
    location: legacy.location,
    lighting: legacy.lighting,
  };
}

function withLegacyPatch(state: OwnedDraftState, patch: Partial<ReportDraft>): OwnedDraftState {
  const reportingPatch: ReportingDraftEdit = {};
  if (Object.hasOwn(patch, 'description')) reportingPatch.confirmedText = patch.description;
  if (Object.hasOwn(patch, 'inputMethod')) {
    reportingPatch.inputMethod = patch.inputMethod === 'voice' ? 'voice' : 'text';
  }
  if (Object.hasOwn(patch, 'incidentDate')) reportingPatch.date = patch.incidentDate;
  if (Object.hasOwn(patch, 'clockTime')) reportingPatch.clockTime = patch.clockTime;
  if (Object.hasOwn(patch, 'timePeriod')) reportingPatch.timePeriod = legacyTimePeriod(patch.timePeriod);
  if (Object.hasOwn(patch, 'location')) reportingPatch.location = draftLocation(patch.location);

  const reportingDraft = editReportingDraft(state.reportingDraft, reportingPatch);
  return {
    ...state,
    reportingDraft,
    legacy: {
      transcriptPending: Object.hasOwn(patch, 'transcriptPending')
        ? patch.transcriptPending ?? false
        : state.legacy.transcriptPending,
      timePeriodSelected: Object.hasOwn(patch, 'timePeriod')
        ? patch.timePeriod !== undefined
        : state.legacy.timePeriodSelected,
      location: Object.hasOwn(patch, 'location') ? patch.location : state.legacy.location,
      lighting: Object.hasOwn(patch, 'lighting') ? patch.lighting : state.legacy.lighting,
    },
  };
}

export function ReportDraftProvider({ children }: PropsWithChildren) {
  const { user } = useAuth();
  const ownerId = user?.id;
  const activeOwner = useRef(ownerId);
  const [state, setState] = useState<OwnedDraftState>(() => createOwnedDraftState(ownerId));
  const stateRef = useRef(state);

  useLayoutEffect(() => {
    activeOwner.current = ownerId;
    if (stateRef.current.ownerId === ownerId) return;
    const next = createOwnedDraftState(ownerId);
    stateRef.current = next;
    setState(next);
  }, [ownerId]);

  const writeState = useCallback((update: (current: OwnedDraftState) => OwnedDraftState) => {
    if (!ownerId || activeOwner.current !== ownerId || stateRef.current.ownerId !== ownerId) return undefined;
    const next = update(stateRef.current);
    stateRef.current = next;
    setState(next);
    return next;
  }, [ownerId]);

  const startOver = useCallback(() => {
    writeState((current) => createOwnedDraftState(current.ownerId));
  }, [writeState]);

  const getCurrentDraft = useCallback(() => {
    if (!ownerId || stateRef.current.ownerId !== ownerId) return undefined;
    return stateRef.current.reportingDraft;
  }, [ownerId]);

  const updateDraft = useCallback((patch: ReportingDraftEdit) => {
    writeState((current) => ({
      ...current,
      reportingDraft: editReportingDraft(current.reportingDraft, patch),
      legacy: Object.hasOwn(patch, 'location')
        ? { ...current.legacy, location: undefined }
        : current.legacy,
    }));
  }, [writeState]);

  const setPrepared = useCallback((response: PreparationResponse, now?: number, demo?: boolean) => {
    writeState((current) => ({
      ...current,
      reportingDraft: setPreparedResultForDraft(current.reportingDraft, response, now, demo),
      legacy: { ...current.legacy, location: undefined },
    }));
  }, [writeState]);

  const beginCreate = useCallback((now?: number): string => {
    let idempotencyKey: string | undefined;
    const next = writeState((current) => {
      const attempt = beginCreateAttemptForDraft(current.reportingDraft, now);
      idempotencyKey = attempt.idempotencyKey;
      return { ...current, reportingDraft: attempt.draft };
    });
    if (!next || !idempotencyKey) throw new ReportDraftError('draft_not_owned');
    return idempotencyKey;
  }, [writeState]);

  const markUncertain = useCallback((idempotencyKey: string) => {
    writeState((current) => ({
      ...current,
      reportingDraft: markUncertainForDraft(current.reportingDraft, idempotencyKey),
    }));
  }, [writeState]);

  const markRuledOut = useCallback((idempotencyKey: string) => {
    writeState((current) => ({
      ...current,
      reportingDraft: markRuledOutForDraft(current.reportingDraft, idempotencyKey),
    }));
  }, [writeState]);

  const clearAfterSuccessfulSubmit = useCallback((idempotencyKey: string) => {
    writeState((current) => {
      if (current.reportingDraft.idempotencyKey !== idempotencyKey) {
        throw new ReportDraftError('idempotency_key_mismatch');
      }
      return createOwnedDraftState(current.ownerId);
    });
  }, [writeState]);

  const completeSuccessfulSubmit = useCallback((
    idempotencyKey: string,
    receipt: ReportingReceiptSummary,
  ) => {
    writeState((current) => {
      if (current.reportingDraft.idempotencyKey !== idempotencyKey) {
        throw new ReportDraftError('idempotency_key_mismatch');
      }
      return { ...createOwnedDraftState(current.ownerId), reportingReceipt: receipt };
    });
  }, [writeState]);

  const updateReportingReceipt = useCallback((patch: Partial<ReportingReceiptSummary>) => {
    writeState((current) => current.reportingReceipt
      ? { ...current, reportingReceipt: { ...current.reportingReceipt, ...patch } }
      : current);
  }, [writeState]);

  const visibleState = useMemo(
    () => state.ownerId === ownerId ? state : createOwnedDraftState(ownerId),
    [ownerId, state],
  );
  const reportingDraft = visibleState.reportingDraft;
  const reportingReceipt = state.ownerId === ownerId ? state.reportingReceipt : undefined;
  const legacyDraft = legacyDraftView(visibleState);
  const receipt = state.ownerId === ownerId ? state.receipt : undefined;

  const setLegacyDraft = useCallback((patch: Partial<ReportDraft>) => {
    writeState((current) => withLegacyPatch(current, patch));
  }, [writeState]);

  const setReceipt = useCallback((nextReceipt: ReportReceipt | undefined) => {
    writeState((current) => nextReceipt
      ? { ...createOwnedDraftState(current.ownerId), receipt: nextReceipt }
      : { ...current, receipt: undefined });
  }, [writeState]);

  const reportingValue = useMemo(() => ({
    draft: reportingDraft,
    reportingReceipt,
    getCurrentDraft,
    updateDraft,
    updateReportingReceipt,
    setPreparedResult: setPrepared,
    beginCreateAttempt: beginCreate,
    markCreateOutcomeUncertain: markUncertain,
    markCreateOutcomeRuledOut: markRuledOut,
    clearAfterSuccessfulSubmit,
    completeSuccessfulSubmit,
    startOver,
  }), [
    reportingDraft,
    reportingReceipt,
    getCurrentDraft,
    updateDraft,
    updateReportingReceipt,
    setPrepared,
    beginCreate,
    markUncertain,
    markRuledOut,
    clearAfterSuccessfulSubmit,
    completeSuccessfulSubmit,
    startOver,
  ]);
  const legacyValue = useMemo(() => ({
    draft: legacyDraft,
    update: setLegacyDraft,
    receipt,
    setReceipt,
    reset: startOver,
  }), [legacyDraft, setLegacyDraft, receipt, setReceipt, startOver]);

  return (
    <ReportingDraftContext.Provider value={reportingValue}>
      <LegacyDraftContext.Provider value={legacyValue}>{children}</LegacyDraftContext.Provider>
    </ReportingDraftContext.Provider>
  );
}

export function useReportingDraft(): ReportingDraftContextValue {
  const value = useContext(ReportingDraftContext);
  if (!value) throw new Error('useReportingDraft must be used inside ReportDraftProvider');
  return value;
}

/** @deprecated Migrate screen consumers to useReportingDraft. */
export function useReportDraft(): LegacyDraftContextValue {
  const value = useContext(LegacyDraftContext);
  if (!value) throw new Error('useReportDraft must be used inside ReportDraftProvider');
  return value;
}

/** @deprecated Legacy screen adapter; API reporting uses the typed reporting contracts. */
export function toSubmission(draft: ReportDraft): ReportSubmission {
  return {
    description: draft.description,
    inputMethod: draft.inputMethod,
    incidentDate: draft.incidentDate,
    clockTime: draft.clockTime,
    timePeriod: draft.timePeriod,
    location: draft.location,
    lighting: draft.lighting,
  };
}
