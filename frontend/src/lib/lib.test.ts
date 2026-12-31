import { describe, expect, it } from 'vitest'
import type { Checkpoint, LatLon, LonLat, RiskLevel, Route } from '../types'
import { formatDuration, formatTime } from './format'
import { blendPixels, NEIGHBOURS, toScale } from './heatmap'
import { MeasuredLine, mileAtHour, riskStretches } from './line'

const DEPARTURE = '2027-01-02T12:00:00+00:00'

const checkpoint = (mile: number, hours: number, level: RiskLevel) =>
  ({
    mile,
    level,
    eta: new Date(Date.parse(DEPARTURE) + hours * 3_600_000).toISOString(),
  }) as Checkpoint

const route = {
  miles: 100,
  checkpoints: [checkpoint(0, 0, 0), checkpoint(50, 1, 0), checkpoint(100, 3, 2)],
} as Route

describe('route line', () => {
  const line = new MeasuredLine([[0, 0], [1, 0], [2, 0]] as LonLat[], 100)

  it('finds the point at a mile', () => {
    expect(line.at(25)[0]).toBeCloseTo(0.5)
    expect(line.at(0)).toEqual([0, 0])
    expect(line.at(500)).toEqual([2, 0])
  })

  it('cuts a stretch and keeps the bends inside it', () => {
    expect(line.between(25, 75).map(([lon]) => Number(lon.toFixed(3)))).toEqual([0.5, 1, 1.5])
  })

  it('changes risk halfway between checkpoints', () => {
    expect(riskStretches(route)).toEqual([
      { from: 0, to: 75, level: 0 },
      { from: 75, to: 100, level: 2 },
    ])
  })

  it('moves the truck at the speed between checkpoints', () => {
    expect(mileAtHour(route, DEPARTURE, 0)).toBe(0)
    expect(mileAtHour(route, DEPARTURE, 2)).toBeCloseTo(75)
    expect(mileAtHour(route, DEPARTURE, 48)).toBe(100)
  })
})

describe('heatmap', () => {
  it('puts readings on the risk scale', () => {
    const wind = [25, 35, 45, 55]
    expect([0, 24.9, 25, 30, 55, 80].map((mph) => Math.floor(toScale(mph, wind)))).toEqual([0, 0, 1, 1, 4, 4])
  })

  it('weights add up to one near the corridor and fade out away from it', () => {
    const points: LatLon[] = [[40, -90], [40.2, -90], [40, -89.8], [40.2, -89.8]]
    const frame = { west: -93, east: -89.5, south: 39.5, north: 40.7, width: 40, height: 20 }
    const { weight, fade } = blendPixels(points, [[-90, 40.1], [-89.8, 40.1]], 20, frame)
    fade.forEach((value, pixel) => {
      if (value === 0) return
      const total = weight.slice(pixel * NEIGHBOURS, (pixel + 1) * NEIGHBOURS).reduce((sum, w) => sum + w, 0)
      expect(total).toBeCloseTo(1, 5)
    })
    expect(Math.max(...fade)).toBe(1)
    expect(fade[0]).toBe(0)
  })
})

describe('format', () => {
  it('shows the local time of the place', () => {
    expect(formatTime(DEPARTURE, 'America/Chicago')).toBe('Sat 6:00 AM CST')
    expect(formatTime(DEPARTURE, 'America/Denver')).toBe('Sat 5:00 AM MST')
  })
  it('shows hours and minutes', () => {
    expect(formatDuration(57_900)).toBe('16 h 5 min')
    expect(formatDuration(1_500)).toBe('25 min')
  })
})
