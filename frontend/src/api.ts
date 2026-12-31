import type { CorridorForecast, Place, Plan, TripRequest } from './types'

async function request<T>(path: string, signal: AbortSignal, body?: unknown): Promise<T> {
  let response: Response
  try {
    response = await fetch(path, {
      signal,
      method: body ? 'POST' : 'GET',
      headers: body ? { 'Content-Type': 'application/json' } : undefined,
      body: body ? JSON.stringify(body) : undefined,
    })
  } catch (error) {
    if (signal.aborted) throw error
    throw new Error('Could not reach the server. Check your connection and try again.')
  }
  const data = await response.json().catch(() => null)
  if (!response.ok || data === null) {
    throw new Error(data?.error ?? 'The server had a problem. Try again in a moment.')
  }
  return data as T
}

export const searchPlaces = (query: string, signal: AbortSignal) =>
  request<Place[]>(`/api/places?q=${encodeURIComponent(query)}`, signal)

export const planTrip = (trip: TripRequest, signal: AbortSignal) =>
  request<Plan>('/api/plans', signal, trip)

export const forecastCorridor = (plan: Plan, signal: AbortSignal) =>
  request<CorridorForecast>('/api/corridor', signal, {
    points: plan.corridor.points,
    departure: plan.trip.departure,
    load_lb: plan.trip.load_lb,
  })
