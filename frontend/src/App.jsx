import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { ThemeProvider } from './theme/ThemeProvider'
import AppShell from './layout/AppShell'
import Overview from './pages/Overview'
import Terminal from './pages/Terminal'
import Placeholder from './pages/Placeholder'

import './styles/tokens.css'
import './styles/base.css'
import './styles/components.css'
import './styles/shell.css'
import './styles/overview.css'

export default function App() {
  return (
    <ThemeProvider>
      <BrowserRouter>
        <Routes>
          <Route element={<AppShell />}>
            <Route index element={<Terminal />} />
            <Route path="overview" element={<Overview />} />
            <Route path="markets" element={<Placeholder />} />
            <Route path="terminal" element={<Navigate to="/" replace />} />
            <Route path="agents" element={<Placeholder />} />
            <Route path="portfolio" element={<Placeholder />} />
            <Route path="activity" element={<Placeholder />} />
            <Route path="settings" element={<Placeholder />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Route>
        </Routes>
      </BrowserRouter>
    </ThemeProvider>
  )
}
