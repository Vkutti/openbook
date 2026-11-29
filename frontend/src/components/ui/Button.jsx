export default function Button({
  variant = 'default',
  size = 'md',
  className = '',
  type = 'button',
  ...props
}) {
  return (
    <button
      type={type}
      className={`ob-btn ob-btn-${variant} ob-btn-${size} ${className}`.trim()}
      {...props}
    />
  )
}
