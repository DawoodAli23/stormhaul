import type { CorridorForecast, HeatLayer, LatLon, LonLat } from '../types'
import { RISK_LEVELS } from './risk'

const LAYERS: HeatLayer[] = ['risk', 'wind', 'rain', 'snow']
const LONGEST_SIDE = 220
export const NEIGHBOURS = 9
const MILES_PER_DEGREE = 69

const mercator = (lat: number) => Math.log(Math.tan(Math.PI / 4 + (lat * Math.PI) / 360))
const inverseMercator = (y: number) => (Math.atan(Math.exp(y)) * 360) / Math.PI - 90

/** Place a reading on the shared 0 to 4 risk scale, linearly between thresholds. */
export function toScale(value: number, thresholds: number[]): number {
  let lower = 0
  for (let i = 0; i < thresholds.length; i++) {
    if (value < thresholds[i]) return i + (value - lower) / (thresholds[i] - lower)
    lower = thresholds[i]
  }
  return thresholds.length
}

/** Colors for scores 0 to 4, as RGBA bytes in 256 steps. */
function buildPalette(): Uint8ClampedArray {
  const colors = RISK_LEVELS.map(({ color }) =>
    [1, 3, 5].map((i) => parseInt(color.slice(i, i + 2), 16)),
  )
  const palette = new Uint8ClampedArray(256 * 4)
  for (let i = 0; i < 256; i++) {
    const score = (i / 255) * 4
    // Hold each level's own color for most of its range and blend only near the boundary,
    // so the heatmap reads the same as the checkpoints.
    const level = Math.min(4, Math.floor(score))
    const blend = level < 4 ? Math.max(0, (score - level - 0.7) / 0.3) : 0
    const next = colors[Math.min(4, level + 1)]
    for (let c = 0; c < 3; c++) palette[i * 4 + c] = colors[level][c] + (next[c] - colors[level][c]) * blend
    // Calm air stays faint so that weather stands out.
    palette[i * 4 + 3] = 255 * Math.min(0.72, 0.1 + 0.42 * Math.min(1, score) + 0.07 * score)
  }
  return palette
}

/**
 * Draws the corridor forecast at any hour.
 *
 * Which forecast points affect a pixel, and by how much, never changes with
 * time, so that is worked out once. Each slider step is then a short weighted
 * sum per pixel, a few milliseconds of work.
 */
export class Heatmap {
  readonly canvas = document.createElement('canvas')
  /** Corners for the map: top left, top right, bottom right, bottom left. */
  readonly corners: [LonLat, LonLat, LonLat, LonLat]
  private readonly context: CanvasRenderingContext2D
  private readonly image: ImageData
  private readonly palette = buildPalette()
  private readonly scores: Record<HeatLayer, Float32Array[]>
  private readonly blend: PixelBlend

  /** `trail` is a sample of points along every route. The heatmap fades out away from it. */
  constructor(forecast: CorridorForecast, reachMiles: number, trail: LonLat[]) {
    const lats = forecast.points.map((point) => point[0])
    const lons = forecast.points.map((point) => point[1])
    const middle = (Math.min(...lats) + Math.max(...lats)) / 2
    const padLat = (reachMiles * 0.5) / MILES_PER_DEGREE
    const padLon = padLat / Math.cos((middle * Math.PI) / 180)
    const west = Math.min(...lons) - padLon
    const east = Math.max(...lons) + padLon
    const south = Math.min(...lats) - padLat
    const north = Math.max(...lats) + padLat
    this.corners = [[west, north], [east, north], [east, south], [west, south]]

    const shape = ((east - west) * Math.PI) / 180 / (mercator(north) - mercator(south))
    const width = Math.max(24, Math.round(shape > 1 ? LONGEST_SIDE : LONGEST_SIDE * shape))
    const height = Math.max(24, Math.round(shape > 1 ? LONGEST_SIDE / shape : LONGEST_SIDE))
    this.canvas.width = width
    this.canvas.height = height
    this.context = this.canvas.getContext('2d')!
    this.image = this.context.createImageData(width, height)

    this.blend = blendPixels(forecast.points, trail, reachMiles, {
      west, east, south, north, width, height,
    })
    this.scores = Object.fromEntries(
      LAYERS.map((layer) => [
        layer,
        Array.from({ length: forecast.hours + 1 }, (_, hour) =>
          Float32Array.from(forecast.series, (series) =>
            layer === 'risk'
              ? series.risk[hour]
              : toScale(series[layer][hour], forecast.thresholds[layer]),
          ),
        ),
      ]),
    ) as Record<HeatLayer, Float32Array[]>
  }

  draw(layer: HeatLayer, hour: number): void {
    const hours = this.scores[layer]
    const before = Math.min(Math.floor(hour), hours.length - 1)
    const now = hours[before]
    const next = hours[Math.min(before + 1, hours.length - 1)]
    const share = hour - before
    const { index, weight, fade } = this.blend
    const pixels = this.image.data

    for (let pixel = 0; pixel < fade.length; pixel++) {
      const out = pixel * 4
      if (fade[pixel] === 0) continue
      let score = 0
      for (let n = pixel * NEIGHBOURS; n < (pixel + 1) * NEIGHBOURS; n++) {
        const place = index[n]
        score += weight[n] * (now[place] + (next[place] - now[place]) * share)
      }
      const color = Math.round((Math.min(4, score) / 4) * 255) * 4
      pixels[out] = this.palette[color]
      pixels[out + 1] = this.palette[color + 1]
      pixels[out + 2] = this.palette[color + 2]
      pixels[out + 3] = this.palette[color + 3] * fade[pixel]
    }
    this.context.putImageData(this.image, 0, 0)
  }
}

interface PixelBlend {
  /** The nearest forecast points to each pixel. */
  index: Uint16Array
  /** How much each of those points counts. Adds up to 1 per pixel. */
  weight: Float32Array
  /** 1 along the corridor, falling to 0 at its edge. */
  fade: Float32Array
}

interface Frame {
  west: number
  east: number
  south: number
  north: number
  width: number
  height: number
}

export function blendPixels(
  points: LatLon[],
  trail: LonLat[],
  reachMiles: number,
  frame: Frame,
): PixelBlend {
  const { west, east, south, north, width, height } = frame
  const index = new Uint16Array(width * height * NEIGHBOURS)
  const weight = new Float32Array(width * height * NEIGHBOURS)
  const fade = new Float32Array(width * height)
  const top = mercator(north)
  const bottom = mercator(south)
  const nearest = new Float64Array(NEIGHBOURS)
  const nearestIndex = new Uint16Array(NEIGHBOURS)
  const spacing = typicalSpacing(points)

  for (let row = 0; row < height; row++) {
    // Rows are spaced as the map projects them, so the picture lines up with the roads.
    const lat = inverseMercator(top + ((row + 0.5) / height) * (bottom - top))
    const lonMiles = MILES_PER_DEGREE * Math.cos((lat * Math.PI) / 180)
    for (let col = 0; col < width; col++) {
      const lon = west + ((col + 0.5) / width) * (east - west)
      const pixel = row * width + col

      let toRoad = Infinity
      for (const [roadLon, roadLat] of trail) {
        const dy = (roadLat - lat) * MILES_PER_DEGREE
        const dx = (roadLon - lon) * lonMiles
        toRoad = Math.min(toRoad, dx * dx + dy * dy)
      }
      const edge = Math.sqrt(toRoad) / reachMiles
      if (edge >= 1) continue
      fade[pixel] = 1 - smoothstep(Math.max(0, (edge - 0.7) / 0.3))

      nearest.fill(Infinity)
      nearestIndex.fill(0)
      for (let p = 0; p < points.length; p++) {
        const dy = (points[p][0] - lat) * MILES_PER_DEGREE
        const dx = (points[p][1] - lon) * lonMiles
        const distance = dx * dx + dy * dy
        if (distance >= nearest[NEIGHBOURS - 1]) continue
        let slot = NEIGHBOURS - 1
        while (slot > 0 && nearest[slot - 1] > distance) {
          nearest[slot] = nearest[slot - 1]
          nearestIndex[slot] = nearestIndex[slot - 1]
          slot--
        }
        nearest[slot] = distance
        nearestIndex[slot] = p
      }

      let total = 0
      for (let n = 0; n < NEIGHBOURS; n++) {
        const w = Number.isFinite(nearest[n]) ? Math.exp(-(nearest[n] - nearest[0]) / (spacing * spacing * 0.8)) : 0
        weight[pixel * NEIGHBOURS + n] = w
        index[pixel * NEIGHBOURS + n] = nearestIndex[n]
        total += w
      }
      for (let n = 0; n < NEIGHBOURS; n++) weight[pixel * NEIGHBOURS + n] /= total
    }
  }
  return { index, weight, fade }
}

const smoothstep = (t: number) => t * t * (3 - 2 * t)

/** Rows of the corridor grid are evenly spaced, so the smallest step north is the spacing. */
function typicalSpacing(points: LatLon[]): number {
  const lats = [...new Set(points.map((point) => point[0]))].sort((a, b) => a - b)
  const gaps = lats.slice(1).map((lat, i) => lat - lats[i])
  return gaps.length ? Math.min(...gaps) * MILES_PER_DEGREE : 10
}
