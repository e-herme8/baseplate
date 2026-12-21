import { useState } from 'react'
import { useLogin } from './api/hooks'

const DEMO_USERS = [
  { username: 'admin', blurb: 'superadmin · wildcard permissions' },
  { username: 'analyst', blurb: 'hello-world:read · notes:read/write' },
  { username: 'viewer', blurb: 'hello-world:read only' },
]

export default function Login() {
  const login = useLogin()
  const [error, setError] = useState<string | null>(null)

  const signIn = (username: string) => {
    setError(null)
    login.mutate(
      { username, password: username },
      { onError: (err) => setError((err as Error).message) },
    )
  }

  return (
    <div className="login-wrap">
      <div className="card login-card">
        <h1 style={{ fontSize: 20 }}>
          Base<span style={{ color: 'var(--accent)' }}>plate</span>
        </h1>
        <p className="muted" style={{ marginTop: 0 }}>
          Pick a demo identity. Each one holds different permissions, so the
          navigation, tool pages and API responses change accordingly.
        </p>

        <div style={{ display: 'grid', gap: 8, marginTop: 16 }}>
          {DEMO_USERS.map((u) => (
            <button
              key={u.username}
              className="btn ghost"
              style={{ textAlign: 'left' }}
              disabled={login.isPending}
              onClick={() => signIn(u.username)}
            >
              <strong>{u.username}</strong>
              <div className="muted" style={{ fontSize: 11 }}>
                {u.blurb}
              </div>
            </button>
          ))}
        </div>

        {error && (
          <p className="muted" style={{ color: 'var(--warn)' }}>
            {error}
          </p>
        )}
      </div>
    </div>
  )
}
