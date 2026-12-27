import { useEffect, useRef, useState } from 'react'

/** A button with a small window under it. It closes with Escape, or when something else is clicked. */
export default function Popover({ label, title, className, button, children, align = 'left' }) {
  const [open, setOpen] = useState(false)
  const box = useRef(null)
  const opener = useRef(null)
  useEffect(() => {
    if (!open) return undefined
    const away = (e) => {
      if (!box.current.contains(e.target)) setOpen(false)
    }
    const onKey = (e) => {
      if (e.key !== 'Escape') return
      e.preventDefault()
      e.stopPropagation()
      setOpen(false)
      opener.current?.focus()
    }
    document.addEventListener('pointerdown', away)
    document.addEventListener('keydown', onKey, true)
    return () => {
      document.removeEventListener('pointerdown', away)
      document.removeEventListener('keydown', onKey, true)
    }
  }, [open])
  return (
    <div className="pop" ref={box}>
      <button ref={opener} type="button" className={className} aria-label={label} title={title || label} aria-expanded={open} onClick={() => setOpen(!open)}>
        {button}
      </button>
      {open && (
        <div className="pop-body" data-align={align} role="dialog" aria-label={label}>
          {typeof children === 'function' ? children(() => setOpen(false)) : children}
        </div>
      )}
    </div>
  )
}
