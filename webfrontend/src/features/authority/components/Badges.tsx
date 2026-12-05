import { AlertTriangle, CheckCircle2, CircleDashed, CircleHelp, CircleOff, Clock3, Eye, Flag, Globe2, Info, XCircle, type LucideIcon } from 'lucide-react'
import { useTranslation } from 'react-i18next'

import type { AnalysisState, CasePriority, CaseStatus, Severity } from '../../../services/authority/types'

// Every badge pairs an icon with words, so nothing relies on colour. Red stays reserved for SOS and errors.
function Badge({ icon: Icon, className, children }: { icon: LucideIcon; className: string; children: string }) {
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-0.5 text-sm font-semibold ${className}`}>
      <Icon className="size-4 shrink-0" aria-hidden />
      {children}
    </span>
  )
}

const severityStyle: Record<Severity, { icon: LucideIcon; className: string }> = {
  high: { icon: AlertTriangle, className: 'border-2 border-warning bg-surface text-warning' },
  medium: { icon: Info, className: 'border-info bg-surface text-info' },
  low: { icon: Info, className: 'border-ink-muted/60 bg-surface text-ink-muted' },
  unknown: { icon: CircleHelp, className: 'border-dashed border-unknown bg-surface text-unknown' },
}

export function SeverityBadge({ severity }: { severity: Severity | undefined }) {
  const { t } = useTranslation('console')
  const value = severity ?? 'unknown'
  return <Badge {...severityStyle[value]}>{t(`severity.${value}`)}</Badge>
}

const statusStyle: Record<CaseStatus, { icon: LucideIcon; className: string }> = {
  open: { icon: CircleDashed, className: 'border-navy bg-surface text-navy' },
  in_review: { icon: Eye, className: 'border-navy bg-surface text-navy' },
  info_requested: { icon: Clock3, className: 'border-info bg-surface text-info' },
  confirmed: { icon: CheckCircle2, className: 'border-success bg-surface text-success' },
  dismissed: { icon: XCircle, className: 'border-unknown bg-surface text-unknown' },
}

export function StatusBadge({ status }: { status: CaseStatus }) {
  const { t } = useTranslation('console')
  return <Badge {...statusStyle[status]}>{t(`status.${status}`)}</Badge>
}

// Only high priority gets a badge; standard is the default and needs no marker.
export function PriorityBadge({ priority }: { priority: CasePriority | undefined }) {
  const { t } = useTranslation('console')
  if (priority !== 'high') return null
  return <Badge icon={Flag} className="border-2 border-navy bg-mint-light text-navy">{t('priority.high')}</Badge>
}

// The analysis stopped before it finished: no summary, type or severity. Shown on the queue card so an officer
// sees it without opening the case. Priority still comes from the backend (high when a warning sign was found first).
export function AnalysisFailedBadge({ analysis }: { analysis: AnalysisState | undefined }) {
  const { t } = useTranslation('console')
  if (analysis !== 'failed') return null
  return <Badge icon={CircleOff} className="border-dashed border-unknown bg-surface text-unknown">{t('failedAnalysis.badge')}</Badge>
}

// A case outside the officer's own regions, seen in the whole-country view: it can be read, not decided.
export function OutsideAreaBadge({ inJurisdiction }: { inJurisdiction: boolean | undefined }) {
  const { t } = useTranslation('console')
  if (inJurisdiction !== false) return null
  return <Badge icon={Globe2} className="border-dashed border-ink-muted bg-surface text-ink-muted">{t('scope.outsideBadge')}</Badge>
}
