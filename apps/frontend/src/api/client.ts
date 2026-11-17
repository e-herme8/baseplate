/**
 * API client — deliberately small and explicit.
 *
 * Three rules it encodes:
 *  1. credentials: 'include'  -> httpOnly cookie auth, no token in JS
 *  2. unwrap {data: ...}      -> one envelope shape for every endpoint
 *  3. typed errors            -> 401 (AuthError) drives redirect, 403 does not
 */

const BASE = '' // same-origin: vite proxies /api in dev, nginx in prod

export class ApiError extends Error {
  status: number
  body: unknown
  constructor(status: number, body: unknown, message: string) {
    super(message)
    this.status = status
    this.body = body
    this.name = 'ApiError'
  }
}

export class AuthError extends ApiError {
  constructor(status: number, body: unknown, message: string) {
    super(status, body, message)
    this.name = 'AuthError'
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch(`${BASE}${path}`, {
    credentials: 'include',
    ...init,
    headers: {
      ...(init.body ? { 'Content-Type': 'application/json' } : {}),
      ...(init.headers || {}),
    },
  })

  const json = (await response.json().catch(() => null)) as
    | { data?: T; detail?: string }
    | null

  if (!response.ok) {
    const detail = json?.detail || `${response.status} ${response.statusText}`
    if (response.status === 401) throw new AuthError(401, json, detail)
    throw new ApiError(response.status, json, detail)
  }
  return (json && 'data' in json ? (json.data as T) : (json as T))
}

export const api = {
  get: <T>(path: string) => request<T>(path),
  post: <T>(path: string, body?: unknown) =>
    request<T>(path, { method: 'POST', body: body === undefined ? undefined : JSON.stringify(body) }),
  del: <T>(path: string) => request<T>(path, { method: 'DELETE' }),
}
