import { useEffect, useState } from 'react'

export function url(path, filters = {}) {
  const params = new URLSearchParams(Object.entries(filters).filter(([, value]) => value != null && value !== ''))
  const query = params.toString()
  return query ? `${path}?${query}` : path
}

export async function api(path, { method = 'GET', body, signal } = {}) {
  const response = await fetch('/api/v1' + path, {
    method, signal,
    headers: method === 'GET' ? { Accept: 'application/json' } : {
      'Content-Type': 'application/json', 'X-Requested-With': 'KinaseAtlas', Accept: 'application/json',
    },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  const content = await response.json().catch(() => null)
  if (!response.ok || !content) {
    const error = new Error(content?.error?.message || `请求失败（HTTP ${response.status}）。`)
    error.status = response.status
    throw error
  }
  return content
}

export function useRequest(path, revision = 0) {
  const [state, setState] = useState({ path: null, loading: true })
  useEffect(() => {
    if (!path) return
    const controller = new AbortController()
    setState({ path, loading: true })
    api(path, { signal: controller.signal }).then(
      value => setState({ path, value, loading: false }),
      error => { if (!controller.signal.aborted) setState({ path, error, loading: false }) },
    )
    return () => controller.abort()
  }, [path, revision])
  return !path ? {} : state.path === path ? state : { loading: true }
}

export const aspects = { BP: '生物过程', CC: '细胞组分', MF: '分子功能' }
export const num = value => value == null ? '—' : value.toLocaleString('zh-CN')
export const day = value => value ? value.slice(0, 10) : '—'
