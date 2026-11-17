import { useMemo, useState } from 'react'
import { useParams } from 'react-router-dom'
import type { ToolEndpoint } from '@baseplate/shared-interfaces'
import { ApiError } from './api/client'
import { useMe, useTool } from './api/hooks'

/**
 * The generic tool page.
 *
 * Everything rendered here comes from manifest.json. A brand-new tool with zero
 * React code already has: a page, a nav entry, permission filtering and a
 * working API console. That is what "no core changes" buys you.
 */
export default function ToolPage() {
  const { toolId } = useParams()
  const tool = useTool(toolId)
  const me = useMe()

  if (tool.isLoading) return <p className="muted">Loading tool…</p>
  if (tool.error || !tool.data) {
    const detail = tool.error instanceof ApiError ? tool.error.message : 'not found'
    return (
      <div className="card">
        <h2>Cannot open this tool</h2>
        <p className="muted">{detail}</p>
      </div>
    )
  }

  const manifest = tool.data
  const held = new Set(me.data?.permissions ?? [])

  const visiblePages = manifest.frontend_pages.filter(
    (page) =>
      (page.requiredPermissions?.length ?? 0) === 0 ||
      (page.requiredPermissions ?? []).some((p) => held.has(p)) ||
      held.has('*'),
  )

  return (
    <div>
      <div className="topbar">
        <div>
          <h1>{manifest.name}</h1>
          <p className="muted" style={{ margin: 0 }}>
            {manifest.description}
          </p>
        </div>
        <div className="row">
          <span className="chip">v{manifest.version}</span>
          <span className="chip">{manifest.id}</span>
        </div>
      </div>

      {visiblePages.length > 0 && (
        <div className="grid" style={{ marginBottom: 26 }}>
          {visiblePages.map((page) => (
            <div className="card" key={page.id}>
              <h2>{page.label}</h2>
              <p className="muted">{page.description}</p>
              <span className="chip">{page.route}</span>
            </div>
          ))}
        </div>
      )}

      <EndpointConsole
        toolId={manifest.id}
        endpoints={manifest.api_endpoints}
        held={held}
      />

      <div className="card" style={{ marginTop: 18 }}>
        <h2>Declared permissions</h2>
        <table>
          <thead>
            <tr>
              <th>Permission</th>
              <th>Hold it?</th>
              <th>Description</th>
            </tr>
          </thead>
          <tbody>
            {manifest.permissions.map((perm) => (
              <tr key={perm.id}>
                <td>
                  <code>{perm.id}</code>
                </td>
                <td style={{ color: held.has(perm.id) || held.has('*') ? 'var(--ok)' : 'var(--text-dim)' }}>
                  {held.has(perm.id) || held.has('*') ? 'yes' : 'no'}
                </td>
                <td className="muted">{perm.description}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}

function EndpointConsole({
  toolId,
  endpoints,
  held,
}: {
  toolId: string
  endpoints: ToolEndpoint[]
  held: Set<string>
}) {
  const [body, setBody] = useState('{\n  "title": "From the UI",\n  "body": "hello"\n}')

  return (
    <div className="card">
      <h2>API console (from manifest.api_endpoints)</h2>
      <p className="muted">
        Undeclared routes are rejected by the backend before they run. Try opening
        <code> /api/tools/{toolId}/_undeclared</code> — it 403s even for admin.
      </p>
      <label className="muted" style={{ display: 'block', margin: '10px 0 6px' }}>
        Request body (POST/PUT/PATCH)
      </label>
      <textarea
        value={body}
        onChange={(event) => setBody(event.target.value)}
        rows={4}
        spellCheck={false}
        style={{ width: '100%', fontFamily: 'var(--mono)', fontSize: 12, background: 'var(--ink-800)', color: 'var(--text)', border: '1px solid rgba(255,255,255,0.14)', borderRadius: 8, padding: 10 }}
      />

      <div style={{ display: 'grid', gap: 8, marginTop: 12 }}>
        {endpoints.map((endpoint) => (
          <EndpointRow
            key={endpoint.id}
            toolId={toolId}
            endpoint={endpoint}
            body={body}
            allowed={
              (endpoint.requiredPermissions?.length ?? 0) === 0 ||
              (endpoint.requiredPermissions ?? []).some((p) => held.has(p)) ||
              held.has('*')
            }
          />
        ))}
      </div>
    </div>
  )
}

function EndpointRow({
  toolId,
  endpoint,
  body,
  allowed,
}: {
  toolId: string
  endpoint: ToolEndpoint
  body: string
  allowed: boolean
}) {
  const initialPath = useMemo(() => endpoint.path.replace(/\{[^}]+\}/g, '1'), [endpoint.path])
  const [path, setPath] = useState(initialPath)
  const [result, setResult] = useState<{ status: number; text: string } | null>(null)
  const [busy, setBusy] = useState(false)

  const run = async () => {
    setBusy(true)
    setResult(null)
    const url = `/api/tools/${toolId}${path}`
    try {
      const payload =
        endpoint.method === 'GET' || endpoint.method === 'DELETE'
          ? undefined
          : (JSON.parse(body || '{}') as unknown)
      const response = await fetch(url, {
        method: endpoint.method,
        credentials: 'include',
        headers: payload ? { 'Content-Type': 'application/json' } : {},
        body: payload ? JSON.stringify(payload) : undefined,
      })
      const text = await response.text()
      setResult({ status: response.status, text })
    } catch (error) {
      setResult({ status: 0, text: (error as Error).message })
    } finally {
      setBusy(false)
    }
  }

  return (
    <div>
      <div className="row">
        <span className="chip" style={{ minWidth: 62, justifyContent: 'center' }}>
          {endpoint.method}
        </span>
        <input
          value={path}
          onChange={(event) => setPath(event.target.value)}
          style={{ flex: 1, fontFamily: 'var(--mono)' }}
        />
        <button className="btn" onClick={run} disabled={busy || !allowed} title={allowed ? '' : 'Missing permission'}>
          {busy ? '…' : allowed ? 'Run' : 'No access'}
        </button>
      </div>
      {result && (
        <>
          <span className={`chip status-${result.status}`}>HTTP {result.status}</span>
          <pre>{result.text}</pre>
        </>
      )}
    </div>
  )
}
