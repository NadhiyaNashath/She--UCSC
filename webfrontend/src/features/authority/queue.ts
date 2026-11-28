import type { AuthorityCase, CaseStatus, Severity } from '../../services/authority/types'

export const queueFilters = ['review', 'waiting', 'closed', 'all'] as const
export type QueueFilter = (typeof queueFilters)[number]

const statusesFor: Record<Exclude<QueueFilter, 'all'>, CaseStatus[]> = {
  review: ['open', 'in_review'],
  waiting: ['info_requested'],
  closed: ['confirmed', 'dismissed'],
}

export const matchesFilter = (item: AuthorityCase, filter: QueueFilter) =>
  filter === 'all' || statusesFor[filter].includes(item.status)

// Unknown severity sits above medium and low so that it is never treated as "low".
const rank: Record<Severity, number> = { high: 0, unknown: 1, medium: 2, low: 3 }

// High priority first (as the decision rules set it), then most serious, then the longest waiting.
export function sortQueue(cases: AuthorityCase[]): AuthorityCase[] {
  return [...cases].sort((a, b) =>
    Number(a.priority !== 'high') - Number(b.priority !== 'high')
    || rank[a.severity ?? 'unknown'] - rank[b.severity ?? 'unknown']
    || (a.receivedAt ?? '').localeCompare(b.receivedAt ?? ''))
}
