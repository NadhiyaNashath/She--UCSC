import { AlertTriangle, CheckCircle2, CircleDashed, CircleHelp, Clock3, Info, PauseCircle, XCircle, type LucideIcon } from 'lucide-react'
import { useTranslation } from 'react-i18next'

import type { CaseStatus, Severity } from '../../../services/authority/types'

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
  pending: { icon: CircleDashed, className: 'border-navy bg-surface text-navy' },
  hold: { icon: PauseCircle, className: 'border-navy bg-surface text-navy' },
  info_requested: { icon: Clock3, className: 'border-info bg-surface text-info' },
  confirmed: { icon: CheckCircle2, className: 'border-success bg-surface text-success' },
  dismissed: { icon: XCircle, className: 'border-unknown bg-surface text-unknown' },
}

export function StatusBadge({ status }: { status: CaseStatus }) {
  const { t } = useTranslation('console')
  return <Badge {...statusStyle[status]}>{t(`status.${status}`)}</Badge>
}
