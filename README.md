# Stormhaul

Stormhaul helps a truck driver pick the safest route. Enter an origin, a destination, a departure time and a load weight. It finds three routes, checks the forecast at each checkpoint for the time the truck will get there, and recommends one.

React and TypeScript frontend, Django backend. No API keys and no database.

## Run it

You need Python 3.12+ and Node 22+.

```sh
cd frontend
npm install
npm run build

cd ../backend
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
python manage.py runserver       # http://localhost:8000
```

Set `DJANGO_DEBUG=1` first (`export DJANGO_DEBUG=1`, or `$env:DJANGO_DEBUG=1` in PowerShell).

To work on the frontend with live reload, keep Django running and use `npm run dev` in `frontend`.

**Tests:** `pytest` in `backend`, `npm test` in `frontend`. They need no network. On every push, GitHub runs both and then plans three real trips in the production container.

**Deploy:** push to GitHub, then in Render choose New, Blueprint, and pick the repository. `render.yaml` and the `Dockerfile` do the rest. Any host that runs a container works if you set `DJANGO_SECRET_KEY` and `DJANGO_ALLOWED_HOSTS`.

## How it decides

1. **Routes.** Valhalla's truck profile gives the quickest route and any alternatives. If fewer than three are clearly different, the planner asks for routes through points to either side of the trip. A route counts as different when no more than 75% of it runs along another one.
2. **Arrival times.** Each stretch of road has its own speed, so the ETA at mile 300 reflects the roads driven to reach it.
3. **Weather.** Each checkpoint uses the Open-Meteo forecast for its own place and arrival time. Wind is interpolated between hours. Rain and snow use the hour that contains the arrival.
4. **Risk.** `backend/planner/risk.py` holds the brief's table and load rules. The worst of wind, rain and snow sets the level.
5. **Recommendation.** Fewest severe miles, then fewest high miles, then lowest average risk, then shortest travel time. Each checkpoint stands for the road halfway to its neighbours, and the average is weighted by those miles.

The heatmap loads after the routes, so the answer appears first. The browser gets 49 hours of data once and works out in advance which forecast points affect each pixel. Moving the slider sends no requests.

## Where the code is

| Path | What it does |
| --- | --- |
| `backend/planner/risk.py` | Risk thresholds and load rules |
| `backend/planner/recommend.py` | Ranking and the sentence that explains it |
| `backend/planner/routing.py` | Route options and position by mile |
| `backend/planner/weather.py` | Forecasts by place and time |
| `backend/planner/services.py` | Puts the plan and the heatmap data together |
| `frontend/src/lib/heatmap.ts` | Heatmap drawing |
| `frontend/src/components/TripMap.tsx` | Map, routes, checkpoints, truck |

## Choices the brief left open

- **No-travel miles rank first.** The brief's order starts at severe miles. A route with a no-travel stretch cannot be driven, so it ranks below every route without one. If all three have one, the app says not to travel.
- **Gaps in the table.** Wind of 34.5 mph is Moderate and 35 is High. For rain and snow, a reading on a shared boundary takes the higher level, and exactly 1.00 in/hr of rain or 3.0 in/hr of snow is Severe because No travel is "more than".
- **Wind means sustained wind.** Gusts are shown on each checkpoint but do not change the level.
- **Snow is depth of new snow** per hour, not melted water.
- **Departure is local time at the origin.** ETAs use the time zone of each checkpoint.
- **Close scores are rounded** (miles to 1, average risk to 0.01) so that a trivial difference does not outrank a much shorter trip.

## Limits

- ETAs assume continuous driving. Rest breaks and hours-of-service rules are not included.
- Valhalla's public server refuses trips over 1,500 km. Longer trips use OSRM car routes with speeds capped at 65 mph, and the app says so.
- Forecasts reach 14 days. A trip that ends later is refused, never shown as low risk.
- To stay inside free limits, nearby checkpoints share a forecast. On most trips that is within about 5 miles. On coast-to-coast trips at 10-mile checkpoints it can be up to about 25 miles.
- These are free public services with no uptime promise. Each URL can be changed with an environment variable (see `backend/config/settings.py`).

## Services used

Routing by [Valhalla](https://valhalla1.openstreetmap.de) (FOSSGIS) and [OSRM](https://project-osrm.org). Weather by [Open-Meteo](https://open-meteo.com). Address search by [Photon](https://photon.komoot.io). Map by [OpenFreeMap](https://openfreemap.org) and MapLibre. Map data © OpenStreetMap contributors.
