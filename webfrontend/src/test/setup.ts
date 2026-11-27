import '@testing-library/jest-dom/vitest'
import { cleanup } from '@testing-library/react'
import { afterEach, vi } from 'vitest'

// Vitest globals are off, so Testing Library does not clean up on its own.
afterEach(cleanup)

// jsdom does not implement scrolling; ScrollToTop calls it on every navigation.
window.scrollTo = vi.fn()
