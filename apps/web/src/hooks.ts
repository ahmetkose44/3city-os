import { useCallback, useEffect, useState } from 'react'
import { api } from './api'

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
