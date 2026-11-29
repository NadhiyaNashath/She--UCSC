import { Info, Loader2, RotateCw } from 'lucide-react'
import type { PropsWithChildren } from 'react'
import { useTranslation } from 'react-i18next'

import { MAX_LIST_ITEMS } from '../../../services/authority/types'
import { Button } from '../../../shared/components/Button'
import { loadErrorKey } from '../errors'
import type { Resource } from '../hooks/useResource'

export function Note({ children }: PropsWithChildren) {
  return (
    <div className="flex gap-3 rounded-md bg-mint-soft px-4 py-3 text-[0.9375rem] text-ink">
      <Info className="mt-1 size-5 shrink-0 text-navy" aria-hidden />
      <div>{children}</div>
    </div>
  )
}

// Lists load page by page up to a limit; say so when there is more than was loaded.
export function TruncatedNotice({ show }: { show: boolean }) {
  const { t } = useTranslation('console')
  return show ? <Note>{t('data.truncated', { count: MAX_LIST_ITEMS })}</Note> : null
}

// Loading and error states. Renders nothing once data is available and the latest load succeeded.
export function ResourceState<T>({ resource }: { resource: Resource<T> }) {
  const { t } = useTranslation('console')
  const { t: tc } = useTranslation()
  if (resource.error) {
    return (
      <div role="alert" className="flex flex-col items-start gap-3 rounded-lg bg-danger/10 px-4 py-4 text-danger">
        <p className="m-0 font-medium">{t(loadErrorKey(resource.error))}</p>
        <Button variant="secondary" onClick={resource.reload} icon={<RotateCw className="size-5" aria-hidden />}>
          {tc('retry')}
        </Button>
      </div>
    )
  }
  if (resource.loading && resource.data === undefined) {
    return (
      <div role="status" className="flex items-center gap-3 py-8 text-ink-muted">
        <Loader2 className="size-6 animate-spin text-navy" aria-hidden />
        {tc('loading')}
      </div>
    )
  }
  return null
}
