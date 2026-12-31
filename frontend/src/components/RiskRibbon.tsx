import type { Stretch } from '../lib/line'
import { riskColor } from '../lib/risk'

/** A strip of road colored by risk. `length` is its full extent, in the same unit. */
export function RiskRibbon({ stretches, length }: { stretches: Stretch[]; length: number }) {
  return (
    <svg className="ribbon" viewBox={`0 0 ${length} 1`} preserveAspectRatio="none" aria-hidden="true">
      {stretches.map((stretch) => (
        <rect
          key={stretch.from}
          x={stretch.from}
          width={Math.max(0, Math.min(stretch.to, length) - stretch.from)}
          height={1}
          fill={riskColor(stretch.level)}
        />
      ))}
    </svg>
  )
}
