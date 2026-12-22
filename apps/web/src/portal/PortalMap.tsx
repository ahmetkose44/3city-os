// County outline, LIRR branches, stations, live trains and water gauges. Drawn from our own data, no outside map tiles.
import * as maplibregl from 'maplibre-gl'
import type { GeoJSONSource } from 'maplibre-gl'
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?url'
import { useEffect, useRef, useState } from 'react'
import type { Any, FC } from '../api'
import type { Conditions, Reference, Train } from './data'

maplibregl.setWorkerUrl(workerUrl)
const fc = (features: Any[]): FC => ({ type: 'FeatureCollection', features })
const point = (lon: number, lat: number, properties: Any) => ({ type: 'Feature', properties, geometry: { type: 'Point', coordinates: [lon, lat] } })

export default function PortalMap({ reference, trains, gauges, station, onStation }: {
  reference: Reference; trains: Train[]; gauges: NonNullable<Conditions['water']['data']>; station: string; onStation: (id: string) => void
}) {
  const el = useRef<HTMLDivElement>(null)
  const map = useRef<maplibregl.Map | null>(null)
  const pick = useRef(onStation)
  pick.current = onStation
  const [ready, setReady] = useState(false)

  useEffect(() => {
    const [x0, y0, x1, y1] = reference.bbox
    const m = new maplibregl.Map({
      container: el.current!, bounds: [[x0, y0 + 0.04], [x1, y1 - 0.04]], fitBoundsOptions: { padding: 24 }, minZoom: 8, maxZoom: 14,
      cooperativeGestures: true, dragRotate: false, pitchWithRotate: false,
      attributionControl: { compact: false, customAttribution: 'Boundaries: Overture Maps, © OpenStreetMap contributors · Rail: MTA' },
      style: {
        version: 8, glyphs: `${location.origin}/fonts/{fontstack}/{range}.pbf`,
        sources: {
          towns: { type: 'geojson', data: reference.towns as Any }, county: { type: 'geojson', data: reference.boundary as Any },
          lines: { type: 'geojson', data: reference.lines as Any },
          stations: { type: 'geojson', data: fc(reference.stations.map(s => point(s.lon, s.lat, { id: s.id, name: s.name }))) as Any },
          trains: { type: 'geojson', data: fc([]) as Any }, gauges: { type: 'geojson', data: fc([]) as Any },
        },
        layers: [
          { id: 'bg', type: 'background', paint: { 'background-color': '#dbe6ee' } },
          { id: 'county', type: 'fill', source: 'county', paint: { 'fill-color': '#f7f5ef' } },
          { id: 'towns', type: 'line', source: 'towns', paint: { 'line-color': '#a9b4c0', 'line-width': 1, 'line-dasharray': [3, 2] } },
          { id: 'county-line', type: 'line', source: 'county', paint: { 'line-color': '#10294d', 'line-width': 1.5 } },
          { id: 'lines', type: 'line', source: 'lines', layout: { 'line-cap': 'round', 'line-join': 'round' }, paint: { 'line-color': ['get', 'color'], 'line-width': ['interpolate', ['linear'], ['zoom'], 9, 2, 13, 4], 'line-opacity': 0.75 } },
          { id: 'gauges', type: 'circle', source: 'gauges', paint: { 'circle-radius': 4, 'circle-color': '#1f7fa6', 'circle-stroke-color': '#fff', 'circle-stroke-width': 1.5 } },
          { id: 'stations', type: 'circle', source: 'stations', paint: { 'circle-radius': ['interpolate', ['linear'], ['zoom'], 9, 2.5, 13, 6], 'circle-color': '#fff', 'circle-stroke-color': '#10294d', 'circle-stroke-width': 1.5 } },
          { id: 'station-on', type: 'circle', source: 'stations', filter: ['==', ['get', 'id'], station], paint: { 'circle-radius': 7, 'circle-color': '#c8501e', 'circle-stroke-color': '#fff', 'circle-stroke-width': 2 } },
          { id: 'station-names', type: 'symbol', source: 'stations', layout: { 'text-field': ['get', 'name'], 'text-font': ['Noto Sans Regular'], 'text-size': 11, 'text-offset': [0, 0.9], 'text-anchor': 'top', 'text-padding': 4, 'text-optional': true }, paint: { 'text-color': '#33455c', 'text-halo-color': '#fff', 'text-halo-width': 1.4 } },
          { id: 'trains', type: 'circle', source: 'trains', paint: { 'circle-radius': 7, 'circle-color': ['coalesce', ['get', 'color'], '#10294d'], 'circle-stroke-color': '#10294d', 'circle-stroke-width': 2 } },
        ],
      },
    })
    map.current = m
    m.addControl(new maplibregl.NavigationControl({ showCompass: false }), 'top-right')
    m.on('load', () => setReady(true))
    const pop = new maplibregl.Popup({ closeButton: false, offset: 10 })
    for (const id of ['stations', 'trains', 'gauges']) {
      m.on('mousemove', id, e => {
        const p = e.features![0].properties
        m.getCanvas().style.cursor = id === 'stations' ? 'pointer' : 'default'
        pop.setLngLat(e.lngLat).setText(p.label ?? p.name).addTo(m)
      })
      m.on('mouseleave', id, () => { m.getCanvas().style.cursor = ''; pop.remove() })
    }
    m.on('click', 'stations', e => pick.current(e.features![0].properties.id))
    return () => { map.current = null; m.remove() }
  }, [reference]) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => { if (ready) map.current?.setFilter('station-on', ['==', ['get', 'id'], station]) }, [ready, station])
  useEffect(() => {
    if (!ready) return
    const late = (n: number | null) => n == null ? '' : n >= 1 ? `, ${n} min late` : ', on time'
    ;(map.current?.getSource('trains') as GeoJSONSource)?.setData(fc(trains.map(t => point(t.lon, t.lat, { color: t.color, label: `${t.branch ?? 'LIRR'} to ${t.destination ?? 'unknown'}${late(t.delay_min)}` }))) as Any)
  }, [ready, trains])
  useEffect(() => {
    if (ready) (map.current?.getSource('gauges') as GeoJSONSource)?.setData(fc(gauges.map(g => point(g.lon, g.lat, { label: `${g.name}: ${g.value} ${g.unit}` }))) as Any)
  }, [ready, gauges])

  return <div className="map" ref={el} role="region" aria-label="Map of LIRR lines, trains and water gauges" />
}
