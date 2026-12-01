import { Moon, Sun } from 'lucide-react'
import { useTheme } from '../../theme/ThemeProvider'

export default function ThemeSelect() {
  const { resolved, setPreference } = useTheme()
  const isDark = resolved === 'dark'

  return (
    <button
      type="button"
      className={`ob-theme-toggle${isDark ? ' is-dark' : ' is-light'}`}
      role="switch"
      aria-checked={isDark}
      aria-label={isDark ? 'Switch to Light Mode' : 'Switch to Dark Mode'}
      title={isDark ? 'Light Mode' : 'Dark Mode'}
      onClick={() => setPreference(isDark ? 'light' : 'dark')}
    >
      <span className="ob-theme-toggle-track" aria-hidden>
        <Sun size={12} strokeWidth={2} className="ob-theme-icon-sun" />
        <Moon size={12} strokeWidth={2} className="ob-theme-icon-moon" />
        <span className="ob-theme-toggle-thumb" />
      </span>
    </button>
  )
}
