import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { ThemeProvider } from './theme/ThemeProvider'
import { AuthProvider } from './auth/AuthProvider'
import AppShell from './layout/AppShell'
import Overview from './pages/Overview'
import Terminal from './pages/Terminal'
import Agents from './pages/Agents'
import Portfolio from './pages/Portfolio'
import Trade from './pages/Trade'
import Markets from './pages/Markets'
import Activity from './pages/Activity'

import './styles/tokens.css'
import './styles/base.css'
import './styles/motion.css'
import './styles/components.css'
import './styles/shell.css'
import './styles/overview.css'
import './styles/pages.css'
import './styles/agents.css'
import './styles/portfolio.css'
import './styles/trade.css'

export default function App() {
  return (
    <ThemeProvider>
      <AuthProvider>
        <BrowserRouter>
          <Routes>
            <Route element={<AppShell />}>
              <Route index element={<Terminal />} />
              <Route path="overview" element={<Overview />} />
              <Route path="markets" element={<Markets />} />
              <Route path="terminal" element={<Navigate to="/" replace />} />
              <Route path="agents" element={<Agents />} />
              <Route path="trade" element={<Trade />} />
              <Route path="portfolio" element={<Portfolio />} />
              <Route path="activity" element={<Activity />} />
              <Route path="settings" element={<Navigate to="/?account=1" replace />} />
              <Route path="*" element={<Navigate to="/" replace />} />
            </Route>
          </Routes>
        </BrowserRouter>
      </AuthProvider>
    </ThemeProvider>
  )
}
