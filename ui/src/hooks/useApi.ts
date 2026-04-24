import { useState, useEffect, useCallback } from 'react'

const BASE = '/api'

export function useFetch<T>(path: string, deps: unknown[] = []) {
  const [data, setData] = useState<T | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const refetch = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const res = await fetch(`${BASE}${path}`)
      if (!res.ok) throw new Error(`HTTP ${res.status}`)
      const json = await res.json()
      setData(json)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Unknown error')
    } finally {
      setLoading(false)
    }
  }, [path])

  useEffect(() => { refetch() }, [refetch, ...deps])

  return { data, loading, error, refetch }
}

export async function triggerSourcing(jdId: string) {
  const res = await fetch(`${BASE}/jobs/${jdId}/source`, { method: 'POST' })
  return res.json()
}

export async function fetchBatches(
  jdId: string,
  params: Record<string, string | number> = {}
) {
  const qs = new URLSearchParams(
    Object.entries(params).reduce((acc, [k, v]) => {
      acc[k] = String(v); return acc
    }, {} as Record<string, string>)
  ).toString()
  const res = await fetch(`${BASE}/jobs/${jdId}/batches${qs ? `?${qs}` : ''}`)
  return res.json()
}
