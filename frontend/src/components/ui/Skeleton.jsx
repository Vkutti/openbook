export default function Skeleton({ height = 16, width = '100%', className = '' }) {
  return (
    <div
      className={`ob-skeleton ${className}`.trim()}
      style={{ height, width }}
      aria-hidden
    />
  )
}
