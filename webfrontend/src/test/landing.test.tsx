import { render, screen } from '@testing-library/react'
import { I18nextProvider } from 'react-i18next'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it } from 'vitest'

import { AppRoutes } from '../app/AppRoutes'
import i18n from '../i18n'

function renderAt(path: string) {
  return render(
    <I18nextProvider i18n={i18n}>
      <MemoryRouter initialEntries={[path]}>
        <AppRoutes />
      </MemoryRouter>
    </I18nextProvider>,
  )
}

describe('landing page', () => {
  it('has exactly one log in link, in the header', () => {
    const { container } = renderAt('/')
    expect(screen.getAllByRole('heading', { level: 1 }).length).toBeGreaterThan(0)
    expect(screen.getAllByRole('link', { name: /log in/i })).toHaveLength(1)
    const hrefs = [...container.querySelectorAll('a')].map((a) => a.getAttribute('href'))
    expect(hrefs.every((href) => href === '/' || href === '/login' || href === '#main')).toBe(true)
  })

  it('shows the not-found page for unknown routes', () => {
    renderAt('/report')
    expect(screen.getByRole('heading', { name: 'Page not found' })).toBeInTheDocument()
    expect(screen.queryByText(/report an incident/i)).not.toBeInTheDocument()
  })
})
