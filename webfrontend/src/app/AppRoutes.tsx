import { Route, Routes } from 'react-router-dom'

import { LoginPage } from '../features/account/LoginPage'
import { RequireOfficer } from '../features/account/RequireOfficer'
import { ConsolePage } from '../features/authority/ConsolePage'
import { LandingPage } from '../features/landing/LandingPage'
import { NotFoundPage } from '../features/landing/NotFoundPage'
import { AppShell } from '../shared/layouts/AppShell'
import { ScrollToTop } from './ScrollToTop'

export function AppRoutes() {
  return (
    <>
      <ScrollToTop />
      <Routes>
        <Route element={<AppShell />}>
          <Route index element={<LandingPage />} />
          <Route path="/login" element={<LoginPage />} />
          <Route element={<RequireOfficer />}>
            <Route path="/console" element={<ConsolePage />} />
          </Route>
          <Route path="*" element={<NotFoundPage />} />
        </Route>
      </Routes>
    </>
  )
}
