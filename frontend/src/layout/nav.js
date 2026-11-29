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
  { to: '/', label: 'Overview', icon: LayoutDashboard, end: true },
  { to: '/markets', label: 'Markets', icon: LineChart },
  { to: '/terminal', label: 'Trading Terminal', icon: CandlestickChart },
  { to: '/agents', label: 'Agents', icon: Bot },
  { to: '/portfolio', label: 'Portfolio', icon: Briefcase },
  { to: '/activity', label: 'Activity', icon: Activity },
  { to: '/settings', label: 'Settings', icon: Settings },
]

export const PAGE_TITLES = {
  '/': 'Market Overview',
  '/markets': 'Markets',
  '/terminal': 'Trading Terminal',
  '/agents': 'Agents',
  '/portfolio': 'Portfolio',
  '/activity': 'Activity',
  '/settings': 'Settings',
}
