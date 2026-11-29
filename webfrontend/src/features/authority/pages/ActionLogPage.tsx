import type { ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'

import { DecisionLabel } from '../components/ActionEntry'
import { ResourceState, TruncatedNotice } from '../components/Notices'
import { actionCaseLabel } from '../caseId'
import { useConsole } from '../consoleContext'
import { useFormat } from '../format'
import { useResource } from '../hooks/useResource'

const columns = ['when', 'who', 'case', 'action', 'why'] as const

export function ActionLogPage() {
  const { t } = useTranslation('console')
  const { source } = useConsole()
  const format = useFormat()
  const actions = useResource('actions', () => source.listActions())
  // Newest first. Entries without a time keep the order the source gave them.
  const entries = actions.data
    ? [...actions.data.items].sort((a, b) => (b.recordedAt ?? '').localeCompare(a.recordedAt ?? ''))
    : undefined

  return (
    <div className="flex flex-col gap-4">
      <h2 className="text-2xl">{t('log.title')}</h2>
      <TruncatedNotice show={actions.data?.truncated === true} />
      <ResourceState resource={actions} />

      {entries && !entries.length ? <p className="m-0 text-ink-muted">{t('log.empty')}</p> : null}
      {entries?.length ? (
        // A table from 768px. Below that each row stacks, so the reason is never off-screen. The explicit roles
        // keep the table semantics when CSS changes the display.
        <div className="rounded-lg border border-line bg-surface shadow-card md:overflow-hidden">
          <table role="table" className="block w-full border-collapse text-left text-[0.9375rem] md:table">
            <caption className="sr-only">{t('log.tableLabel')}</caption>
            <thead role="rowgroup" className="sr-only bg-mint-soft md:not-sr-only md:table-header-group">
              <tr role="row">
                {columns.map((column) => (
                  <th key={column} role="columnheader" scope="col" className="px-4 py-3 font-bold">{t(`log.columns.${column}`)}</th>
                ))}
              </tr>
            </thead>
            <tbody role="rowgroup" className="block md:table-row-group">
              {entries.map((entry) => {
                const text = format.actionText(entry)
                const cells: Record<(typeof columns)[number], ReactNode> = {
                  when: format.timestamp(entry.recordedAt),
                  who: text.officer ?? <span className="text-ink-muted">{t('notProvided')}</span>,
                  case: <Link to={`/console/cases/${encodeURIComponent(entry.caseId)}`} className="font-semibold whitespace-nowrap text-navy underline">{actionCaseLabel(entry)}</Link>,
                  action: <DecisionLabel decision={entry.decision} />,
                  why: <span className="whitespace-pre-wrap">{text.reason}</span>,
                }
                return (
                  <tr key={entry.id} role="row" className="block border-t border-line py-2 align-top first:border-t-0 md:table-row md:py-0 md:first:border-t">
                    {columns.map((column) => (
                      <td key={column} role="cell" className="flex gap-3 px-4 py-1 break-words md:table-cell md:max-w-md md:py-3">
                        <span className="w-24 shrink-0 text-sm text-ink-muted md:hidden" aria-hidden>{t(`log.columns.${column}`)}</span>
                        <span className="min-w-0">{cells[column]}</span>
                      </td>
                    ))}
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      ) : null}
    </div>
  )
}
