import { memo } from 'react'
import { formatDuration, formatNumber, formatTime } from '../lib/format'
import { riskStretches } from '../lib/line'
import { RISK_LEVELS } from '../lib/risk'
import type { Plan, Route } from '../types'
import { RiskRibbon } from './RiskRibbon'

interface Props {
  plan: Plan
  selected: number
  onSelect: (id: number) => void
}

export const RouteList = memo(function RouteList({ plan, selected, onSelect }: Props) {
  const { recommendation } = plan
  const ranked = [...plan.routes].sort((a, b) => a.rank - b.rank)
  return (
    <section aria-labelledby="routes-heading">
      <h2 id="routes-heading">Routes</h2>
      <p className={recommendation.travel_advised ? 'verdict' : 'verdict stop'}>
        <strong>
          {recommendation.travel_advised
            ? `Take ${ranked[0].name}.`
            : 'Do not travel at this time.'}
        </strong>{' '}
        {recommendation.reason}
      </p>
      <ol className="routes">
        {ranked.map((route) => (
          <li key={route.id}>
            <button
              type="button"
              className="route"
              aria-pressed={route.id === selected}
              onClick={() => onSelect(route.id)}
            >
              <span className="route-head">
                <span className="route-name">{route.name}</span>
                {route.rank === 1 && recommendation.travel_advised && (
                  <span className="tag">Recommended</span>
                )}
              </span>
              <span className="route-facts">
                <b>{formatDuration(route.seconds)}</b>
                <span>{formatNumber(route.miles)} mi</span>
                <span>Arrives {formatTime(route.arrival, route.arrival_timezone)}</span>
              </span>
              <RiskRibbon stretches={riskStretches(route)} length={route.miles} />
              <span className="route-risk">{describeRisk(route)}</span>
            </button>
          </li>
        ))}
      </ol>
      {plan.notices.map((notice) => (
        <p className="notice" key={notice}>
          {notice}
        </p>
      ))}
    </section>
  )
})

/** Such as "12 mi severe, 40 mi high, 210 mi moderate. Average risk 0.62 of 4." */
function describeRisk(route: Route): string {
  const parts = route.miles_by_level
    .map((miles, level) => ({ miles, label: RISK_LEVELS[level].label.toLowerCase() }))
    .slice(1)
    .reverse()
    .filter(({ miles }) => miles > 0)
    .map(({ miles, label }) => `${formatNumber(Math.max(1, miles))} mi ${label}`)
  const levels = parts.length ? parts.join(', ') : 'Low risk all the way'
  return `${levels}. Average risk ${route.average_risk.toFixed(2)} of 4.`
}
