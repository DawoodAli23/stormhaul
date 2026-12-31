import { memo, useEffect, useRef } from 'react'
import { formatNumber, formatTime } from '../lib/format'
import { riskColor, riskLabel } from '../lib/risk'
import type { Route } from '../types'

interface Props {
  route: Route
  interval: number
  selected: number | null
  onSelect: (routeId: number, index: number | null) => void
}

export const CheckpointTable = memo(function CheckpointTable({
  route,
  interval,
  selected,
  onSelect,
}: Props) {
  const current = useRef<HTMLTableRowElement>(null)
  useEffect(() => {
    current.current?.scrollIntoView({ block: 'nearest' })
  }, [selected])

  return (
    <section aria-labelledby="checkpoints-heading">
      <h2 id="checkpoints-heading">Checkpoints on {route.name}</h2>
      <p className="hint">Every {interval} miles, with the forecast for the hour you arrive.</p>
      <table className="checkpoints">
        <thead>
          <tr>
            <th scope="col">Mile</th>
            <th scope="col">Arrival</th>
            <th scope="col">Risk</th>
            <th scope="col">
              Wind <small>mph</small>
            </th>
            <th scope="col">
              Rain <small>in/hr</small>
            </th>
            <th scope="col">
              Snow <small>in/hr</small>
            </th>
          </tr>
        </thead>
        <tbody>
          {route.checkpoints.map((checkpoint, index) => (
            <tr
              key={checkpoint.mile}
              ref={index === selected ? current : undefined}
              className={index === selected ? 'selected' : undefined}
              onClick={() => onSelect(route.id, index)}
            >
              <th scope="row">
                <button type="button" aria-label={`Show mile ${formatNumber(checkpoint.mile)} on the map`}>
                  {formatNumber(checkpoint.mile)}
                </button>
              </th>
              <td>{formatTime(checkpoint.eta, checkpoint.timezone)}</td>
              <td>
                <i className="dot" style={{ background: riskColor(checkpoint.level) }} />
                {riskLabel(checkpoint.level)}
              </td>
              <td className="number">{checkpoint.wind_mph.toFixed(0)}</td>
              <td className="number">{checkpoint.rain_in_hr.toFixed(2)}</td>
              <td className="number">{checkpoint.snow_in_hr.toFixed(1)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  )
})
