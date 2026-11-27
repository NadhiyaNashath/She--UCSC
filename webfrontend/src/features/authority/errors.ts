import { ApiRequestError } from '../../services/api/client'

const status = (error: unknown) => (error instanceof ApiRequestError ? error.status : undefined)

export function loadErrorKey(error: unknown): string {
  switch (status(error)) {
    case 0: return 'errors.network'
    case 403: return 'errors.forbidden'
    case 404: return 'errors.notFound'
    case -1: return 'errors.configuration'
    case -2: return 'errors.unexpected'
    default: return 'errors.load'
  }
}

export function submitErrorKey(error: unknown): string {
  switch (status(error)) {
    case 403: return 'errors.forbidden'
    case 404: return 'errors.notFound'
    case 409: return 'errors.conflict'
    case 422: return 'errors.rejected'
    case -1: return 'errors.configuration'
    // Anything else (timeout, lost connection, server error, unreadable reply) may or may not have been saved.
    default: return 'errors.uncertain'
  }
}
