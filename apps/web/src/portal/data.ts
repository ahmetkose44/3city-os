// Public portal API: open data, no sign-in.
import { useEffect, useState } from 'react'
import type { FC } from '../api'

export type Status = 'live' | 'stale' | 'unavailable'
export type Block<T> = { status: Status; fetched_at: string | null; attribution: string; data: T | null }
export type Route = { name: string; color: string; text_color: string }
export type Reference = {
  name: string; timezone: string; bbox: [number, number, number, number]; default_station: string; forecast_place: string
  stations: { id: string; name: string; lat: number; lon: number; accessible: boolean }[]
  routes: Record<string, Route>; lines: FC; boundary: FC['features'][number]; towns: FC
}
export type Train = { id: string; lat: number; lon: number; branch: string | null; color: string | null; destination: string | null; delay_min: number | null }
export type Transit = {
  rail: { status: Status; fetched_at: string | null; running: number | null; late: number | null; trains: Train[] }
  alerts: { status: Status; items: { id: string; title: string; description: string | null; branches: string[] }[] }
  subway: { stop: string; name: string; status: Status; trains: { time: number; line: string; color: string | null; text_color: string | null; destination: string | null }[] }[]
}
export type Departures = {
  status: Status; fetched_at: string | null; station: string
  departures: { trip_id: string; time: number; branch: string | null; color: string | null; destination: string | null; cancelled: boolean; delay_min: number | null }[]
}
export type Conditions = {
  alerts: Block<{ id: string; event: string; level: string; headline: string | null; area: string | null; instruction: string | null; expires: string | null; url: string | null }[]>
  forecast: Block<{ name: string; day: boolean; temp: number; unit: string; wind: string; short: string; rain_pct: number | null }[]>
  tides: Block<{ station: { name: string; lat: number; lon: number }; at: string; level_ft: number; predicted_ft: number | null; above_predicted_ft: number | null }>
  water: Block<{ site: string; name: string; measure: string; value: number; unit: string; at: string; lat: number; lon: number }[]>
  disasters: Block<{ number: number; type: string; incident: string; title: string; declared: string; url: string }[]>
}

/** GET on a timer. A failed refresh keeps the last answer and sets `failed`, so the page can say so. */
export function useLive<T>(path: string | null, ms: number) {
  const [data, setData] = useState<T | null>(null)
  const [failed, setFailed] = useState(false)
  useEffect(() => {
    if (!path) return
    let on = true
    setData(null)
    const load = () => fetch(path).then(r => { if (!r.ok) throw new Error(String(r.status)); return r.json() })
      .then(d => { if (on) { setData(d); setFailed(false) } }).catch(() => { if (on) setFailed(true) })
    load()
    const t = ms ? setInterval(load, ms) : undefined
    return () => { on = false; clearInterval(t) }
  }, [path, ms])
  return { data, failed }
}
