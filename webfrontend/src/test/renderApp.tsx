import { render } from '@testing-library/react'
import { I18nextProvider } from 'react-i18next'
import { MemoryRouter } from 'react-router-dom'

import { AppRoutes } from '../app/AppRoutes'
import { AuthProvider } from '../features/account/AuthProvider'
import i18n from '../i18n'

export function renderApp(path: string) {
  return render(
    <I18nextProvider i18n={i18n}>
      <MemoryRouter initialEntries={[path]}>
        <AuthProvider>
          <AppRoutes />
        </AuthProvider>
      </MemoryRouter>
    </I18nextProvider>,
  )
}
