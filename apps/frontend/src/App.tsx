import { Navigate, Route, Routes } from 'react-router-dom'
import { useMe, useRegistry } from './api/hooks'
import type { ToolManifest } from '@baseplate/shared-interfaces'
import Login from './Login'
import Home from './Home'
import ToolPage from './ToolPage'

function Shell({ user, tools }: { user: { username: string; roles: string[] }; tools: ToolManifest[] }) {
  return (
    <div className="shell">
      <aside className="nav">
        <div className="brand">
          Launch<span>pad</span>
        </div>
        <div className="nav-sub">Platform shell</div>

        <a className="nav-item" href="/">
          <span className="nav-dot" /> Overview
        </a>

        {tools.map((tool) => (
          <a className="nav-item" href={`/t/${tool.id}`} key={tool.id}>
            <span className="nav-dot" /> {tool.name}
          </a>
        ))}

        <div style={{ marginTop: 'auto', paddingTop: 20 }}>
          <div className="muted">
            Signed in as <strong>{user.username}</strong>
            <br />
            {user.roles.join(', ') || 'no roles'}
          </div>
        </div>
      </aside>

      <main className="main">
        <Routes>
          <Route path="/" element={<Home tools={tools} />} />
          <Route path="/t/:toolId" element={<ToolPage />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </main>
    </div>
  )
}

export default function App() {
  const me = useMe()
  const tools = useRegistry(!!me.data)

  if (me.isLoading) return <div className="main muted">Loading shell…</div>
  if (!me.data) return <Login />

  return <Shell user={me.data} tools={tools.data ?? []} />
}
