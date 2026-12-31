import { useEffect, useMemo, useRef, useState } from 'react'
import { formatNumber, formatTime } from '../lib/format'
import { hoursAfter, mergeStretches, mileAtHour, type Stretch } from '../lib/line'
import { LAYER_KEYS, RISK_LEVELS } from '../lib/risk'
import type { HeatLayer, Plan, Route } from '../types'
import { RiskRibbon } from './RiskRibbon'

const LAST_HOUR = 48
const HOURS_PER_SECOND = 4
const TICKS = [0, 12, 24, 36, 48]

interface Props {
  plan: Plan
  route: Route
  hour: number
  onHourChange: (hour: number) => void
  layer: HeatLayer
  onLayerChange: (layer: HeatLayer) => void
  ready: boolean
  error: string
  onRetry: () => void
}

export function ForecastDock(props: Props) {
  const { plan, route, hour, onHourChange, layer, onLayerChange, ready, error, onRetry } = props
  const { departure, timezone } = plan.trip
  const [playing, setPlaying] = usePlayback(hour, onHourChange)
  const driving = useMemo(() => stretchesByHour(route, departure), [route, departure])

  const time = formatTime(Date.parse(departure) + hour * 3_600_000, timezone)
  const mile = mileAtHour(route, departure, hour)
  const position = mile >= route.miles ? 'Truck has arrived' : `Truck at mile ${formatNumber(mile)}`
  const key = LAYER_KEYS[layer]

  return (
    <section className="dock" aria-label="Weather along the trip, next 48 hours">
      <div className="dock-top">
        <button
          type="button"
          className="play"
          disabled={!ready}
          onClick={() => {
            if (!playing && hour >= LAST_HOUR) onHourChange(0)
            setPlaying(!playing)
          }}
        >
          {playing ? 'Pause' : 'Play'}
        </button>
        <p className="clock">
          <b>{time}</b>
          <span>{position}</span>
        </p>
        <fieldset className="segments layers">
          <legend className="visually-hidden">Heatmap shows</legend>
          {(Object.keys(LAYER_KEYS) as HeatLayer[]).map((name) => (
            <label key={name}>
              <input
                type="radio"
                name="layer"
                checked={layer === name}
                onChange={() => onLayerChange(name)}
              />
              <span>{LAYER_KEYS[name].name}</span>
            </label>
          ))}
        </fieldset>
      </div>

      <div className="timeline">
        <RiskRibbon stretches={driving} length={LAST_HOUR} />
        <input
          type="range"
          min={0}
          max={LAST_HOUR}
          step={0.25}
          value={hour}
          disabled={!ready}
          aria-label="Hours after departure"
          aria-valuetext={`${time}. ${position}`}
          onChange={(event) => {
            setPlaying(false)
            onHourChange(Number(event.target.value))
          }}
        />
        <div className="ticks" aria-hidden="true">
          {TICKS.map((tick) => (
            <span key={tick}>{tick ? `${tick} h` : 'Depart'}</span>
          ))}
        </div>
      </div>

      {error ? (
        <p className="dock-note" role="alert">
          The heatmap could not load. {error}{' '}
          <button type="button" className="quiet" onClick={onRetry}>
            Load heatmap
          </button>
        </p>
      ) : (
        <ul className="key" aria-label={`Colors for ${key.name.toLowerCase()}`}>
          {!ready && <li>Loading the heatmap</li>}
          {ready &&
            key.ranges.map((range, level) => (
              <li key={range}>
                <i className="dot" style={{ background: RISK_LEVELS[level].color }} />
                {range}
              </li>
            ))}
          {ready && key.unit && <li>{key.unit}</li>}
        </ul>
      )}
    </section>
  )
}

/** The same risk stretches as the route list, but laid out by hour instead of mile. */
function stretchesByHour(route: Route, departure: string): Stretch[] {
  const hours = route.checkpoints.map((checkpoint) => hoursAfter(departure, checkpoint.eta))
  return mergeStretches(
    route.checkpoints.map(({ level }, i) => ({
      level,
      to: i + 1 < hours.length ? (hours[i] + hours[i + 1]) / 2 : hours[i],
    })),
  ).filter((stretch) => stretch.from < LAST_HOUR)
}

/** Moves the hour forward smoothly, at the same pace on any screen. */
function usePlayback(hour: number, onHourChange: (hour: number) => void) {
  const [playing, setPlaying] = useState(false)
  const latest = useRef(hour)
  latest.current = hour

  useEffect(() => {
    if (!playing) return
    let frame = 0
    let previous = performance.now()
    const step = (now: number) => {
      const next = Math.min(LAST_HOUR, latest.current + ((now - previous) / 1000) * HOURS_PER_SECOND)
      previous = now
      onHourChange(next)
      if (next >= LAST_HOUR) setPlaying(false)
      else frame = requestAnimationFrame(step)
    }
    frame = requestAnimationFrame(step)
    return () => cancelAnimationFrame(frame)
  }, [playing, onHourChange])

  return [playing, setPlaying] as const
}
