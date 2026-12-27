const base = {
  width: 18,
  height: 18,
  viewBox: '0 0 24 24',
  fill: 'none',
  stroke: 'currentColor',
  strokeWidth: 1.8,
  strokeLinecap: 'round',
  strokeLinejoin: 'round',
  'aria-hidden': true,
  focusable: false,
}

export const Gear = (p) => (
  <svg {...base} {...p}>
    <circle cx="12" cy="12" r="3.2" />
    <path d="M19.4 14.5a1.6 1.6 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.6 1.6 0 0 0-1.8-.3 1.6 1.6 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.6 1.6 0 0 0-1-1.5 1.6 1.6 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.6 1.6 0 0 0 .3-1.8 1.6 1.6 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.6 1.6 0 0 0 1.5-1 1.6 1.6 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.6 1.6 0 0 0 1.8.3h0a1.6 1.6 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.6 1.6 0 0 0 1 1.5h0a1.6 1.6 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.6 1.6 0 0 0-.3 1.8v0a1.6 1.6 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.6 1.6 0 0 0-1.5 1z" />
  </svg>
)

export const Close = (p) => (
  <svg {...base} {...p}>
    <path d="M6 6l12 12M18 6L6 18" />
  </svg>
)

export const ChevronDown = (p) => (
  <svg {...base} {...p}>
    <path d="M7 10l5 5 5-5" />
  </svg>
)

export const Undo = (p) => (
  <svg {...base} {...p}>
    <path d="M9 14L4 9l5-5M4 9h10.500a5.500 5.500 0 0 1 0 11H11" />
  </svg>
)

export const Redo = (p) => (
  <svg {...base} {...p}>
    <path d="M15 14l5-5-5-5M20 9H9.500a5.500 5.500 0 0 0 0 11H13" />
  </svg>
)

export const Clip = (p) => (
  <svg {...base} {...p}>
    <path d="M20 11.500l-8.300 8.300a5.200 5.200 0 0 1-7.400-7.400l8.700-8.700a3.500 3.500 0 0 1 5 5l-8.700 8.700a1.700 1.700 0 0 1-2.500-2.500l7.900-7.900" />
  </svg>
)

export const Bin = (p) => (
  <svg {...base} {...p}>
    <path d="M4.500 7h15M9.500 7V4.500h5V7M6.500 7l1 13h9l1-13M10 11v5.500M14 11v5.500" />
  </svg>
)

export const Palette = (p) => (
  <svg {...base} {...p}>
    <path d="M12 3.500a8.500 8.500 0 1 0 0 17c1.400 0 2-1 1.600-2.200-.5-1.600.4-2.800 2-2.800h1.700c1.900 0 3.200-1.300 3.200-3.300C20.500 7.300 16.700 3.500 12 3.500z" />
    <path d="M7.500 12.500h.01M9.500 8.300h.01M14.300 7.800h.01" strokeWidth="2.600" />
  </svg>
)

export const Play = (p) => (
  <svg {...base} {...p}>
    <path d="M3.500 5h17v11h-17zM9 20.500h6M12 16v4.500M10.300 8l4 2.500-4 2.500z" />
  </svg>
)

export const ChevronLeft = (p) => (
  <svg {...base} {...p}>
    <path d="M14.500 5.500L8 12l6.500 6.500" />
  </svg>
)

export const ChevronRight = (p) => (
  <svg {...base} {...p}>
    <path d="M9.500 5.500L16 12l-6.500 6.500" />
  </svg>
)

export const Grid = (p) => (
  <svg {...base} {...p}>
    <path d="M4 5h7v5.500H4zM13 5h7v5.500h-7zM4 13.500h7V19H4zM13 13.500h7V19h-7z" />
  </svg>
)

export const Pointer = (p) => (
  <svg {...base} {...p}>
    <circle cx="12" cy="12" r="2.500" fill="currentColor" />
    <path d="M12 3.500V6M12 18v2.500M3.500 12H6M18 12h2.500" />
  </svg>
)

export const Swap = (p) => (
  <svg {...base} {...p}>
    <path d="M4 8.500h14.500M15 5l3.500 3.500L15 12M20 15.500H5.500M9 12l-3.500 3.500L9 19" />
  </svg>
)

export const Speech = (p) => (
  <svg {...base} {...p}>
    <path d="M4 5h16v11H10l-4.500 4v-4H4z" />
  </svg>
)

export const Check = (p) => (
  <svg {...base} {...p}>
    <path d="M5 12.5l4.5 4.5L19 7.5" />
  </svg>
)

export const Alert = (p) => (
  <svg {...base} {...p}>
    <path d="M12 4l9 16H3z" />
    <path d="M12 10v4.5M12 17.4v.1" />
  </svg>
)

export const Download = (p) => (
  <svg {...base} {...p}>
    <path d="M12 4v11M7.5 10.5L12 15l4.5-4.5M5 19h14" />
  </svg>
)

export const Turn = (p) => (
  <svg {...base} {...p}>
    <path d="M19 12a7 7 0 1 1-2.500-5.400M19 3.500V8h-4.500" />
  </svg>
)

export const Copy = (p) => (
  <svg {...base} {...p}>
    <path d="M8 8h11v12H8zM5 16V4h11" />
  </svg>
)

export const Eye = ({ off, ...p }) => (
  <svg {...base} {...p}>
    <path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z" />
    <circle cx="12" cy="12" r="2.8" />
    {off && <path d="M4 4l16 16" />}
  </svg>
)

export const Glass = (p) => (
  <svg {...base} {...p}>
    <circle cx="11" cy="11" r="6.500" />
    <path d="M16 16l4.500 4.500" />
  </svg>
)

export const Globe = (p) => (
  <svg {...base} {...p}>
    <circle cx="12" cy="12" r="8.500" />
    <path d="M3.500 12h17M12 3.500c2.600 2.400 3.700 5.200 3.700 8.500s-1.100 6.100-3.700 8.500c-2.600-2.400-3.700-5.200-3.700-8.500s1.100-6.100 3.700-8.500z" />
  </svg>
)

export const Star = (p) => (
  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinejoin="round" {...p}>
    <path d="m12 3.500 2.600 5.400 5.900.8-4.300 4.100 1 5.900L12 16.900l-5.200 2.800 1-5.900-4.300-4.100 5.900-.8z" />
  </svg>
)
export const Page = (p) => (
  <svg {...base} {...p}>
    <path d="M7 3h7l4 4v14H7z" />
    <path d="M14 3v4h4M10 12h5M10 16h5" />
  </svg>
)

export const Mark = (p) => (
  <svg width="26" height="26" viewBox="0 0 32 32" aria-hidden="true" focusable="false" {...p}>
    <rect x="7" y="3" width="21" height="26" rx="3" fill="var(--paper)" stroke="var(--ink)" strokeWidth="2" />
    <path d="M4 8.5h6M4 13.5h6M4 18.5h6M4 23.5h6" stroke="var(--ink)" strokeWidth="2" strokeLinecap="round" />
    <path d="M15 9.5h8M15 14h8" stroke="var(--source)" strokeWidth="2" strokeLinecap="round" />
    <path d="m15 21.5 2.8 2.8 5.2-5.4" fill="none" stroke="var(--result)" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" />
  </svg>
)
