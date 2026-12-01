import {
  Activity,
  Bot,
  Briefcase,
  CandlestickChart,
  LayoutDashboard,
  LineChart,
  Settings,
} from 'lucide-react'

export const NAV_ITEMS = [
  { to: '/', label: 'Terminal', icon: CandlestickChart, end: true },
  { to: '/overview', label: 'Overview', icon: LayoutDashboard },
  { to: '/markets', label: 'Markets', icon: LineChart },
  { to: '/agents', label: 'Agents', icon: Bot },
  { to: '/portfolio', label: 'Portfolio', icon: Briefcase },
  { to: '/activity', label: 'Activity', icon: Activity },
  { to: '/settings', label: 'Settings', icon: Settings },
]

export const PAGE_TITLES = {
  '/': 'Terminal',
  '/overview': 'Overview',
  '/markets': 'Markets',
  '/agents': 'Agents',
  '/portfolio': 'Portfolio',
  '/activity': 'Activity',
  '/settings': 'Settings',
}
