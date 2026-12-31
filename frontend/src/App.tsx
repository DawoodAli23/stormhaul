import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { forecastCorridor, planTrip } from './api'
import { CheckpointTable } from './components/CheckpointTable'
import { ForecastDock } from './components/ForecastDock'
import { RouteList } from './components/RouteList'
import { TripForm } from './components/TripForm'
import { formatNumber, formatTime } from './lib/format'
import type { CorridorForecast, HeatLayer, Plan, TripRequest } from './types'

const TripMap = lazy(() => import('./components/TripMap'))

export function App() {
  const [plan, setPlan] = useState<Plan | null>(null)
  const [forecast, setForecast] = useState<CorridorForecast | null>(null)
  const [forecastError, setForecastError] = useState('')
  const [planning, setPlanning] = useState(false)
  const [error, setError] = useState('')
  const [editing, setEditing] = useState(true)
  const [routeId, setRouteId] = useState(0)
  const [checkpoint, setCheckpoint] = useState<number | null>(null)
  const [hour, setHour] = useState(0)
  const [layer, setLayer] = useState<HeatLayer>('risk')
  const running = useRef<AbortController | null>(null)

  useEffect(() => () => running.current?.abort(), [])

  const loadForecast = useCallback(async (forPlan: Plan, signal: AbortSignal) => {
    setForecastError('')
    try {
      const corridor = await forecastCorridor(forPlan, signal)
      if (!signal.aborted) setForecast(corridor)
    } catch (problem) {
      if (!signal.aborted) setForecastError((problem as Error).message)
    }
  }, [])

  const submit = useCallback(
    async (trip: TripRequest) => {
      running.current?.abort()
      const controller = new AbortController()
      running.current = controller
      setPlanning(true)
      setError('')
      try {
        const next = await planTrip(trip, controller.signal)
        if (controller.signal.aborted) return
        setPlan(next)
        setRouteId(next.recommendation.route_id)
        setCheckpoint(null)
        setHour(0)
        setForecast(null)
        setEditing(false)
        // The routes are ready to read now, so the heatmap loads behind them.
        void loadForecast(next, controller.signal)
      } catch (problem) {
        if (!controller.signal.aborted) setError((problem as Error).message)
      } finally {
        if (running.current === controller) setPlanning(false)
      }
    },
    [loadForecast],
  )

  const selectRoute = useCallback((id: number) => {
    setRouteId(id)
    setCheckpoint(null)
  }, [])

  const selectCheckpoint = useCallback((id: number, index: number | null) => {
    setRouteId(id)
    setCheckpoint(index)
  }, [])

  const route = useMemo(() => plan?.routes.find((option) => option.id === routeId), [plan, routeId])

  return (
    <div className={plan ? 'app has-plan' : 'app'}>
      <main className="panel">
        <header className="masthead">
          <h1>Stormhaul</h1>
          <p>Truck routes ranked by the weather you will drive through.</p>
        </header>

        {plan && !editing && (
          <section className="trip-summary" aria-label="Trip">
            <p>
              <strong>
                {plan.trip.origin.label} to {plan.trip.destination.label}
              </strong>
              <br />
              {formatTime(plan.trip.departure, plan.trip.timezone)}, {formatNumber(plan.trip.load_lb)} lb
            </p>
            <button type="button" className="quiet" onClick={() => setEditing(true)}>
              Change trip
            </button>
          </section>
        )}
        <div hidden={!editing}>
          <TripForm planning={planning} error={error} onSubmit={submit} />
        </div>

        {plan && route && (
          <>
            <RouteList plan={plan} selected={routeId} onSelect={selectRoute} />
            <CheckpointTable
              route={route}
              interval={plan.trip.interval_miles}
              selected={checkpoint}
              onSelect={selectCheckpoint}
            />
          </>
        )}
      </main>

      <div className="stage">
        <Suspense fallback={<p className="map-note">Loading the map</p>}>
          <TripMap
            plan={plan}
            forecast={forecast}
            layer={layer}
            hour={hour}
            routeId={routeId}
            checkpoint={checkpoint}
            onSelectCheckpoint={selectCheckpoint}
          />
        </Suspense>
        {plan && route && (
          <ForecastDock
            plan={plan}
            route={route}
            hour={hour}
            onHourChange={setHour}
            layer={layer}
            onLayerChange={setLayer}
            ready={forecast !== null}
            error={forecastError}
            onRetry={() => void loadForecast(plan, running.current!.signal)}
          />
        )}
      </div>
    </div>
  )
}
