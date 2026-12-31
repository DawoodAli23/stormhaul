import { useEffect, useId, useRef, useState } from 'react'
import { searchPlaces } from '../api'
import type { Place } from '../types'

const TYPING_PAUSE_MS = 220

interface Props {
  label: string
  text: string
  /** `place` is set only when the text is a suggestion the person picked. */
  onChange: (text: string, place: Place | null) => void
}

/** Address box with suggestions, usable by keyboard and screen reader. */
export function PlaceInput({ label, text, onChange }: Props) {
  const id = useId()
  const [query, setQuery] = useState('')
  const [options, setOptions] = useState<Place[]>([])
  const [active, setActive] = useState(-1)
  const [open, setOpen] = useState(false)
  const box = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (query.trim().length < 3) {
      setOptions([])
      return
    }
    const controller = new AbortController()
    const timer = setTimeout(async () => {
      try {
        const found = await searchPlaces(query.trim(), controller.signal)
        setOptions(found)
        setActive(-1)
      } catch {
        if (!controller.signal.aborted) setOptions([])
      }
    }, TYPING_PAUSE_MS)
    return () => {
      clearTimeout(timer)
      controller.abort()
    }
  }, [query])

  const pick = (place: Place) => {
    onChange(place.label, place)
    setQuery('')
    setOpen(false)
  }

  const showing = open && options.length > 0

  return (
    <div
      className="field place"
      ref={box}
      onBlur={(event) => {
        if (!box.current?.contains(event.relatedTarget)) setOpen(false)
      }}
    >
      <label htmlFor={id}>{label}</label>
      <input
        id={id}
        role="combobox"
        aria-expanded={showing}
        aria-controls={`${id}-list`}
        aria-autocomplete="list"
        aria-activedescendant={showing && active >= 0 ? `${id}-${active}` : undefined}
        autoComplete="off"
        placeholder="City or address"
        required
        value={text}
        onFocus={(event) => event.target.select()}
        onChange={(event) => {
          onChange(event.target.value, null)
          setQuery(event.target.value)
          setOpen(true)
        }}
        onKeyDown={(event) => {
          if (!showing) return
          if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
            event.preventDefault()
            const step = event.key === 'ArrowDown' ? 1 : -1
            setActive((active + step + options.length) % options.length)
          } else if (event.key === 'Enter' && active >= 0) {
            event.preventDefault()
            pick(options[active])
          } else if (event.key === 'Escape') {
            setOpen(false)
          }
        }}
      />
      {showing && (
        <ul id={`${id}-list`} role="listbox" aria-label={`${label} suggestions`}>
          {options.map((option, index) => (
            <li
              key={option.label}
              id={`${id}-${index}`}
              role="option"
              aria-selected={index === active}
              onMouseDown={(event) => event.preventDefault()}
              onClick={() => pick(option)}
            >
              {option.label}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
