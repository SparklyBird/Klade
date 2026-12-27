import { useId, useState } from 'react'
import { Palette } from './Icons.jsx'
import Popover from './Popover.jsx'
import { THEMES, saveTheme, savedTheme } from './themes.js'

/** A small drawing of the window in the colors of a theme. */
function Art({ theme }) {
  if (!theme.desk) {
    const [day, dark] = [THEMES.find((t) => t.id === 'bright'), THEMES.find((t) => t.id === 'dark')]
    return (
      <svg viewBox="0 0 64 40" aria-hidden="true">
        <rect width="64" height="40" fill={day.desk} />
        <path d="M64 0v40H22L42 0z" fill={dark.desk} />
        <rect x="8" y="9" width="20" height="23" rx="2" fill={day.paper} />
        <rect x="36" y="9" width="20" height="23" rx="2" fill={dark.paper} />
        <path d="M12 15h11M12 20h8" stroke={day.ink} strokeWidth="2" />
        <path d="M40 15h11M40 20h8" stroke={dark.ink} strokeWidth="2" />
      </svg>
    )
  }
  return (
    <svg viewBox="0 0 64 40" aria-hidden="true">
      <rect width="64" height="40" fill={theme.desk} />
      <rect x="7" y="8" width="33" height="25" rx="2" fill={theme.paper} stroke={theme.ink} strokeOpacity=".25" />
      <rect x="44" y="8" width="13" height="25" rx="2" fill={theme.paper} stroke={theme.ink} strokeOpacity=".25" />
      <path d="M12 15h18M12 20h13" stroke={theme.ink} strokeWidth="2" />
      <rect x="12" y="25" width="12" height="4.500" rx="1" fill={theme.mark} />
    </svg>
  )
}

export default function ThemeMenu() {
  const name = useId()
  const [theme, setTheme] = useState(savedTheme)
  return (
    <Popover label="Look of the app" className="engine theme-button" align="right" button={<Palette width={17} height={17} />}>
      <p className="pop-title">Look of the app</p>
      <div className="themes" role="radiogroup" aria-label="Look of the app">
        {THEMES.map((t) => (
          <label key={t.id}>
            <input
              type="radio"
              name={name}
              checked={theme === t.id}
              onChange={() => {
                setTheme(t.id)
                saveTheme(t.id)
              }}
            />
            <Art theme={t} />
            <span>{t.name}</span>
          </label>
        ))}
      </div>
    </Popover>
  )
}
