import { NavLink } from 'react-router-dom'
import { NAV_ITEMS } from './nav'

/** Mobile drawer only — desktop nav lives in TopNav. */
export default function Sidebar() {
  return (
    <aside className="ob-sidebar" aria-label="Mobile navigation">
      <div className="ob-brand">
        <div className="ob-brand-mark" aria-hidden>
          OB
        </div>
        <div className="ob-brand-text">
          <div className="ob-brand-name">OpenBook</div>
          <div className="ob-brand-sub">Simulated desk</div>
        </div>
      </div>

      <nav className="ob-nav">
        {NAV_ITEMS.map(({ to, label, icon: Icon, end }) => (
          <NavLink
            key={to}
            to={to}
            end={Boolean(end)}
            className={({ isActive }) => `ob-nav-item${isActive ? ' active' : ''}`}
          >
            <Icon size={17} strokeWidth={1.75} />
            <span className="ob-nav-label">{label}</span>
          </NavLink>
        ))}
      </nav>

      <div className="ob-sidebar-foot">
        <div className="ob-sidebar-foot-text">
          Public market observation only. Not a real exchange — simulation for research and demos.
        </div>
      </div>
    </aside>
  )
}
