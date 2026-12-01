import {
  Activity,
  Bot,
  Briefcase,
  CandlestickChart,
  LayoutDashboard,
  LineChart,
  TrendingUp,
} from 'lucide-react'

export const NAV_ITEMS = [
  { to: '/', label: 'Terminal', icon: CandlestickChart, end: true },
  { to: '/trade', label: 'Trade', icon: TrendingUp },
  { to: '/overview', label: 'Overview', icon: LayoutDashboard },
  { to: '/markets', label: 'Markets', icon: LineChart },
  { to: '/agents', label: 'Agents', icon: Bot },
  { to: '/portfolio', label: 'Portfolio', icon: Briefcase },
  { to: '/activity', label: 'Activity', icon: Activity },
]

export const PAGE_TITLES = {
  '/': 'Terminal',
  '/trade': 'Trade',
  '/overview': 'Overview',
  '/markets': 'Markets',
  '/agents': 'Agents',
  '/portfolio': 'Portfolio',
  '/activity': 'Activity',
}
