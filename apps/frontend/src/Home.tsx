import { Link } from 'react-router-dom'
import type { ToolManifest } from '@baseplate/shared-interfaces'

export default function Home({ tools }: { tools: ToolManifest[] }) {
  return (
    <div>
      <div className="topbar">
        <div>
          <h1>Overview</h1>
          <p className="muted" style={{ margin: 0 }}>
            {tools.length} tool{tools.length === 1 ? '' : 's'} discovered at startup. This page
            reads the registry — it does not know any tool by name.
          </p>
        </div>
      </div>

      <div className="grid">
        {tools.map((tool) => (
          <Link to={`/t/${tool.id}`} key={tool.id} className="card link" style={{ color: 'inherit' }}>
            <div className="row" style={{ justifyContent: 'space-between' }}>
              <h2 style={{ margin: 0 }}>{tool.name}</h2>
              <span className="chip">v{tool.version}</span>
            </div>
            <p className="muted">{tool.description}</p>
            <div className="row">
              {tool.tags.map((tag) => (
                <span className="chip" key={tag}>
                  {tag}
                </span>
              ))}
              <span className="chip">{tool.api_endpoints.length} endpoints</span>
            </div>
          </Link>
        ))}

        {tools.length === 0 && (
          <div className="card">
            <h2>No tools visible</h2>
            <p className="muted">
              Either nothing is in <code>app/tools/</code>, or your permissions filter them all
              out. Try signing in as <strong>admin</strong>.
            </p>
          </div>
        )}
      </div>
    </div>
  )
}
