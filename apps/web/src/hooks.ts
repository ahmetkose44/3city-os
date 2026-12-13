import { useCallback, useEffect, useRef, useState } from 'react'
import { api, type Any } from './api'

// Belirli aralıklarla yenilenen GET isteği. key değişince (ör. kiracı) yeniden yükler.
export function usePoll<T>(path: string | null, key: string, ms = 30000) {
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState<string | null>(null)
  const load = useCallback(() => {
    if (!path) return
    api.get<T>(path).then(d => { setData(d); setError(null) }).catch(e => setError(String(e.message ?? e)))
  }, [path, key]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    setData(null)
    load()
    if (!ms) return
    const t = setInterval(load, ms)
    return () => clearInterval(t)
  }, [load, ms])
  return { data, error, reload: load }
}

// Sunucudan anlık olay akışı (SSE). Bağlantı koparsa tarayıcı kendisi yeniden bağlanır.
export function useEventStream(path: string, event: string, onEvent: (data: Any) => void) {
  const [live, setLive] = useState(false)
  const cb = useRef(onEvent)
  cb.current = onEvent
  useEffect(() => {
    const es = new EventSource(path)
    es.addEventListener('hello', () => setLive(true))
    es.addEventListener(event, e => { try { cb.current(JSON.parse((e as MessageEvent).data)) } catch { /* bozuk olay */ } })
    es.onerror = () => setLive(false)
    return () => { es.close(); setLive(false) }
  }, [path, event])
  return live
}
