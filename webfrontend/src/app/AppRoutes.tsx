import { Route, Routes } from 'react-router-dom'

import { OfficerLoginPlaceholder } from '../features/authority/OfficerLoginPlaceholder'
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
          {/* Placeholder until officer sign-in is built; see webfrontend/README.md. */}
          <Route path="/login" element={<OfficerLoginPlaceholder />} />
          <Route path="*" element={<NotFoundPage />} />
        </Route>
      </Routes>
    </>
  )
}
