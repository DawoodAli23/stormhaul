export interface Place {
  label: string
  lat: number
  lon: number
}

export interface TripRequest {
  origin: Place
  destination: Place
  /** Wall-clock time at the origin, such as 2027-01-02T06:00. */
  departure: string
  load_lb: number
  interval_miles: number
}

/** 0 Low, 1 Moderate, 2 High, 3 Severe, 4 No travel. */
export type RiskLevel = 0 | 1 | 2 | 3 | 4

export interface Checkpoint {
  mile: number
  lat: number
  lon: number
  eta: string
  timezone: string
  level: RiskLevel
  reasons: string[]
  wind_mph: number
  gust_mph: number
  rain_in_hr: number
  snow_in_hr: number
  temperature_f: number
}

export interface Route {
  id: number
  rank: number
  name: string
  profile: 'truck' | 'car'
  miles: number
  seconds: number
  arrival: string
  arrival_timezone: string
  /** Miles at each risk level, Low first. */
  miles_by_level: number[]
  average_risk: number
  worst_level: RiskLevel
  line: LonLat[]
  checkpoints: Checkpoint[]
}

export interface Plan {
  trip: Omit<TripRequest, 'departure'> & { departure: string; timezone: string }
  routes: Route[]
  recommendation: { route_id: number; travel_advised: boolean; reason: string }
  corridor: { points: LatLon[]; reach_miles: number }
  notices: string[]
}

export type HeatLayer = 'risk' | 'wind' | 'rain' | 'snow'

export interface CorridorForecast {
  start: string
  hours: number
  points: LatLon[]
  /** One entry per point, each with a value for every hour from 0 to `hours`. */
  series: Record<HeatLayer, number[]>[]
  thresholds: Record<Exclude<HeatLayer, 'risk'>, number[]>
}

export type LonLat = [number, number]
export type LatLon = [number, number]
