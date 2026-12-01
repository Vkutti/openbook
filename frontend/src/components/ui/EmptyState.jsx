export default function EmptyState({ title = 'No Data', detail }) {
  return (
    <div className="ob-empty">
      <div className="ob-empty-title">{title}</div>
      {detail ? <div className="ob-empty-detail muted">{detail}</div> : null}
    </div>
  )
}
