import { Monitor, Moon, Sun } from 'lucide-react'
import { useTheme } from '../../theme/ThemeProvider'

const OPTIONS = [
  { id: 'light', label: 'Light', icon: Sun },
  { id: 'dark', label: 'Dark', icon: Moon },
  { id: 'system', label: 'System', icon: Monitor },
]

export default function ThemeSelect() {
  const { preference, setPreference } = useTheme()

  return (
    <div className="ob-theme-select" role="group" aria-label="Theme">
      {OPTIONS.map(({ id, label, icon: Icon }) => (
        <button
          key={id}
          type="button"
          className={`ob-theme-btn${preference === id ? ' active' : ''}`}
          aria-pressed={preference === id}
          title={label}
          onClick={() => setPreference(id)}
        >
          <Icon size={15} strokeWidth={1.75} />
          <span className="ob-theme-label">{label}</span>
        </button>
      ))}
    </div>
  )
}
