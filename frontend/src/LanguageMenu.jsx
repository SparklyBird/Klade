import { useId } from 'react'
import { LANGUAGES } from './i18n.js'
import { Globe } from './Icons.jsx'
import Popover from './Popover.jsx'

/** The names stand in their own language, so everybody finds the way back. */
export default function LanguageMenu({ value, onChange }) {
  const name = useId()
  return (
    <Popover
      label="Language of the window"
      className="engine lang-button"
      align="right"
      button={
        <>
          <Globe width={17} height={17} />
          <span translate="no">{value.toUpperCase()}</span>
        </>
      }
    >
      {(close) => (
        <div className="langs" role="radiogroup" aria-label="Language of the window">
          {LANGUAGES.map(([id, own]) => (
            <label key={id}>
              <input
                type="radio"
                name={name}
                checked={value === id}
                onChange={() => {
                  onChange(id)
                  close()
                }}
              />
              <span translate="no" lang={id}>
                {own}
              </span>
            </label>
          ))}
        </div>
      )}
    </Popover>
  )
}
