import type { Checkpoint, LonLat, Route } from '../types'

const EARTH_RADIUS_MILES = 3958.7613
const radians = (degrees: number) => (degrees * Math.PI) / 180

function milesBetween(a: LonLat, b: LonLat): number {
  const h =
    Math.sin(radians(b[1] - a[1]) / 2) ** 2 +
    Math.cos(radians(a[1])) * Math.cos(radians(b[1])) * Math.sin(radians(b[0] - a[0]) / 2) ** 2
  return 2 * EARTH_RADIUS_MILES * Math.asin(Math.sqrt(Math.min(1, h)))
}

/** A route line that can be cut or read at any mile. */
export class MeasuredLine {
  private readonly miles: number[] = [0]

  constructor(
    private readonly points: LonLat[],
    totalMiles: number,
  ) {
    for (let i = 1; i < points.length; i++) {
      this.miles.push(this.miles[i - 1] + milesBetween(points[i - 1], points[i]))
    }
    // The line was simplified for drawing, so stretch it back to the real road length.
    const stretch = totalMiles / this.miles[points.length - 1]
    this.miles = this.miles.map((mile) => mile * stretch)
  }

  at(mile: number): LonLat {
    const after = this.firstAfter(mile)
    if (after === 0) return this.points[0]
    if (after === -1) return this.points[this.points.length - 1]
    const span = this.miles[after] - this.miles[after - 1]
    const share = span ? (mile - this.miles[after - 1]) / span : 0
    const [a, b] = [this.points[after - 1], this.points[after]]
    return [a[0] + (b[0] - a[0]) * share, a[1] + (b[1] - a[1]) * share]
  }

  between(from: number, to: number): LonLat[] {
    const inside = this.points.filter((_, i) => this.miles[i] > from && this.miles[i] < to)
    return [this.at(from), ...inside, this.at(to)]
  }

  /** Evenly spaced points from end to end. */
  sample(count: number): LonLat[] {
    const total = this.miles[this.miles.length - 1]
    return Array.from({ length: count }, (_, i) => this.at((total * i) / (count - 1)))
  }

  private firstAfter(mile: number): number {
    let low = 0
    let high = this.miles.length
    while (low < high) {
      const middle = (low + high) >> 1
      if (this.miles[middle] < mile) low = middle + 1
      else high = middle
    }
    return low === this.miles.length ? -1 : low
  }
}

export interface Stretch {
  from: number
  to: number
  level: Checkpoint['level']
}

/** Runs of road at one risk level. Levels change halfway between checkpoints. */
export function riskStretches(route: Route): Stretch[] {
  return mergeStretches(
    route.checkpoints.map(({ mile, level }, i) => {
      const next = route.checkpoints[i + 1]
      return { level, to: next ? (mile + next.mile) / 2 : route.miles }
    }),
  )
}

/** Join neighbours at the same level. Each part starts where the one before it ends. */
export function mergeStretches(parts: Omit<Stretch, 'from'>[]): Stretch[] {
  const merged: Stretch[] = []
  for (const { to, level } of parts) {
    const last = merged.at(-1)
    if (last?.level === level) last.to = to
    else merged.push({ from: last?.to ?? 0, to, level })
  }
  return merged
}

/** Where the truck is after some hours of driving, in miles from the origin. */
export function mileAtHour(route: Route, departure: string, hour: number): number {
  const time = Date.parse(departure) + hour * 3_600_000
  const next = route.checkpoints.findIndex((checkpoint) => Date.parse(checkpoint.eta) >= time)
  if (next === 0) return 0
  if (next === -1) return route.miles
  const [a, b] = [route.checkpoints[next - 1], route.checkpoints[next]]
  const share = (time - Date.parse(a.eta)) / (Date.parse(b.eta) - Date.parse(a.eta))
  return a.mile + (b.mile - a.mile) * share
}

export const hoursAfter = (departure: string, moment: string) =>
  (Date.parse(moment) - Date.parse(departure)) / 3_600_000
