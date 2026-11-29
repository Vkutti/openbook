import { useLocation } from 'react-router-dom'
import { PAGE_TITLES } from '../layout/nav'

export default function Placeholder() {
  const { pathname } = useLocation()
  const title = PAGE_TITLES[pathname] || 'OpenBook'

  return (
    <div className="ob-placeholder">
      <h2>{title}</h2>
      <p>
        This workspace is wired into the OpenBook shell and design system. Full {title.toLowerCase()}{' '}
        experience ships next — navigation and themes already apply here.
      </p>
    </div>
  )
}
