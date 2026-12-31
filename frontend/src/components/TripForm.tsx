import { type FormEvent, memo, useState } from 'react'
import { searchPlaces } from '../api'
import { localDateTime } from '../lib/format'
import type { Place, TripRequest } from '../types'
import { PlaceInput } from './PlaceInput'

const INTERVALS = [10, 25, 50]
const LAST_DAY_AHEAD = 13

const CHICAGO: Place = { label: 'Chicago, Illinois', lat: 41.87556, lon: -87.62442 }
const DENVER: Place = { label: 'Denver, Colorado', lat: 39.73924, lon: -104.98486 }

interface Props {
  planning: boolean
  error: string
  onSubmit: (trip: TripRequest) => void
}

interface PlaceEntry {
  text: string
  place: Place | null
}

export const TripForm = memo(function TripForm({ planning, error, onSubmit }: Props) {
  const [origin, setOrigin] = useState<PlaceEntry>({ text: CHICAGO.label, place: CHICAGO })
  const [destination, setDestination] = useState<PlaceEntry>({ text: DENVER.label, place: DENVER })
  const [departure, setDeparture] = useState(() => localDateTime(1, 6))
  const [load, setLoad] = useState('42000')
  const [interval, setInterval] = useState(25)
  const [placeError, setPlaceError] = useState('')
  const [searching, setSearching] = useState(false)

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    setPlaceError('')
    setSearching(true)
    try {
      const [from, to] = await Promise.all([resolve(origin), resolve(destination)])
      setOrigin({ text: from.label, place: from })
      setDestination({ text: to.label, place: to })
      onSubmit({
        origin: from,
        destination: to,
        departure,
        load_lb: Number(load),
        interval_miles: interval,
      })
    } catch (problem) {
      setPlaceError((problem as Error).message)
    } finally {
      setSearching(false)
    }
  }

  const busy = planning || searching
  const message = placeError || error

  return (
    <form className="trip-form" onSubmit={submit}>
      <PlaceInput
        label="Origin"
        text={origin.text}
        onChange={(text, place) => setOrigin({ text, place })}
      />
      <PlaceInput
        label="Destination"
        text={destination.text}
        onChange={(text, place) => setDestination({ text, place })}
      />
      <div className="field">
        <label htmlFor="departure">Departure, local time at origin</label>
        <input
          id="departure"
          type="datetime-local"
          required
          min={localDateTime(0, 0)}
          max={localDateTime(LAST_DAY_AHEAD, 23)}
          value={departure}
          onChange={(event) => setDeparture(event.target.value)}
        />
      </div>
      <div className="field">
        <label htmlFor="load">Load weight, lb</label>
        <input
          id="load"
          type="number"
          inputMode="numeric"
          required
          min={1}
          max={100000}
          step={1}
          value={load}
          onChange={(event) => setLoad(event.target.value)}
        />
      </div>
      <fieldset className="field">
        <legend>Check the weather every</legend>
        <div className="segments">
          {INTERVALS.map((miles) => (
            <label key={miles}>
              <input
                type="radio"
                name="interval"
                checked={interval === miles}
                onChange={() => setInterval(miles)}
              />
              <span>{miles} mi</span>
            </label>
          ))}
        </div>
      </fieldset>
      <button type="submit" className="primary" disabled={busy}>
        {busy ? 'Planning routes' : 'Plan routes'}
      </button>
      <p className="form-status" role="status">
        {busy && 'Finding three routes and checking the weather along each one. This can take a few seconds.'}
      </p>
      {message && !busy && (
        <p className="form-error" role="alert">
          {message}
        </p>
      )}
    </form>
  )
})

/** Text typed without picking a suggestion uses the best match. */
async function resolve({ text, place }: PlaceEntry): Promise<Place> {
  if (place) return place
  const [best] = await searchPlaces(text.trim(), new AbortController().signal)
  if (!best) throw new Error(`No match for "${text.trim()}". Try a city and state.`)
  return best
}
