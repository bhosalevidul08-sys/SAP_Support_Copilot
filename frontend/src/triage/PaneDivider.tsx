export function PaneDivider({ width, onResize }: { width: number; onResize: (width: number) => void }) {
  const resize = (value: number) => onResize(Math.max(25, Math.min(55, value)))
  return <div role="separator" aria-label="Resize ticket input pane" aria-orientation="vertical"
    tabIndex={0} aria-valuemin={25} aria-valuemax={55} aria-valuenow={width}
    className="pane-divider"
    onKeyDown={event => {
      const change = event.key === 'ArrowLeft' ? -2 : event.key === 'ArrowRight' ? 2 : 0
      if (change) { event.preventDefault(); resize(width + change) }
    }}
    onPointerDown={event => { if (event.button === 0) event.currentTarget.setPointerCapture(event.pointerId) }}
    onPointerMove={event => {
      const parent = event.currentTarget.parentElement
      if (!parent || !event.currentTarget.hasPointerCapture(event.pointerId)) return
      const bounds = parent.getBoundingClientRect()
      resize(Math.round((event.clientX - bounds.left) / bounds.width * 100))
    }} />
}
