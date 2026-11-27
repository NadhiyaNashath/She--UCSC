import { useTranslation } from 'react-i18next'

import type { AuthorityAction } from '../../../services/authority/types'
import { useFormat } from '../format'
import { decisionIcons } from '../decisionIcons'

export function DecisionLabel({ decision }: { decision: AuthorityAction['decision'] }) {
  const { t } = useTranslation('console')
  if (!decision) return <span className="text-ink-muted">{t('notProvided')}</span>
  const Icon = decisionIcons[decision]
  return (
    <span className="inline-flex items-center gap-2 font-semibold">
      <Icon className="size-4 shrink-0 text-navy" aria-hidden />
      {t(`decisions.${decision}.label`)}
    </span>
  )
}

// One log entry on a case: what, who, when and why.
export function ActionEntry({ entry }: { entry: AuthorityAction }) {
  const { t } = useTranslation('console')
  const format = useFormat()
  const text = format.actionText(entry)
  return (
    <li className="flex flex-col gap-1 rounded-md border border-line p-4">
      <DecisionLabel decision={entry.decision} />
      <span className="text-sm text-ink-muted">
        {t('log.byAt', { officer: text.officer ?? t('notProvided'), time: format.timestamp(entry.recordedAt) })}
      </span>
      <span className="whitespace-pre-wrap break-words">{text.reason}</span>
    </li>
  )
}
