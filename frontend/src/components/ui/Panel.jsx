export default function Panel({ title, action, children, className = '', bodyClassName = '' }) {
  return (
    <section className={`ob-panel ${className}`.trim()}>
      {(title || action) && (
        <header className="ob-panel-header">
          <h2>{title}</h2>
          {action ? <div className="ob-panel-action">{action}</div> : null}
        </header>
      )}
      <div className={`ob-panel-body ${bodyClassName}`.trim()}>{children}</div>
    </section>
  )
}
