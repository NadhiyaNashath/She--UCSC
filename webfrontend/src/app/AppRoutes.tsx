import { Navigate, Route, Routes } from 'react-router-dom'

import { LoginPage } from '../features/account/LoginPage'
import { RequireOfficer } from '../features/account/RequireOfficer'
import { ConsoleLayout } from '../features/authority/ConsoleLayout'
import { ActionLogPage } from '../features/authority/pages/ActionLogPage'
import { CaseQueuePage } from '../features/authority/pages/CaseQueuePage'
import { HotspotMapPage } from '../features/authority/pages/HotspotMapPage'
import { PatternsPage } from '../features/authority/pages/PatternsPage'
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
            <Route path="/console" element={<ConsoleLayout />}>
              <Route index element={<Navigate to="cases" replace />} />
              <Route path="cases/:caseId?" element={<CaseQueuePage />} />
              <Route path="map" element={<HotspotMapPage />} />
              <Route path="actions" element={<ActionLogPage />} />
              <Route path="patterns/:patternId?" element={<PatternsPage />} />
              <Route path="*" element={<NotFoundPage />} />
            </Route>
          </Route>
          <Route path="*" element={<NotFoundPage />} />
        </Route>
      </Routes>
    </>
  )
}
