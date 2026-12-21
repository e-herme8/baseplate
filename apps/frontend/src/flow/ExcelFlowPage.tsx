import { useCallback, useEffect, useMemo, useState } from 'react'
import ReactFlow, {
  Background,
  Controls,
  MiniMap,
  addEdge as rfAddEdge,
  useEdgesState,
  useNodesState,
  type Connection,
  type Node,
} from 'reactflow'
import 'reactflow/dist/style.css'
import { flowApi, type StepTypeSpec, type Workpaper, type WorkpaperSummary } from './api'
import StepNode from './StepNode'

const nodeTypes = { step: StepNode }

interface SelectedOutput {
  columns: string[]
  rows: Record<string, unknown>[]
  row_count: number
  truncated: boolean
}

export default function ExcelFlowPage() {
  const [workpapers, setWorkpapers] = useState<WorkpaperSummary[]>([])
  const [active, setActive] = useState<Workpaper | null>(null)
  const [catalog, setCatalog] = useState<StepTypeSpec[]>([])
  const [selected, setSelected] = useState<string | null>(null)
  const [output, setOutput] = useState<SelectedOutput | null>(null)
  const [configDraft, setConfigDraft] = useState('')
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState<string | null>(null)

  const [nodes, setNodes, onNodesChange] = useNodesState([])
  const [edges, setEdges, onEdgesChange] = useEdgesState([])

  const refreshList = useCallback(async () => {
    setWorkpapers(await flowApi.list())
  }, [])

  const loadWorkpaper = useCallback(async (id: string) => {
    const wp = await flowApi.get(id)
    setActive(wp)
    setNodes(
      wp.steps.map((s) => ({
        id: s.id,
        type: 'step',
        position: { x: s.position_x, y: s.position_y },
        data: {
          label: s.name,
          stepType: s.step_type,
          category: catalog.find((c) => c.type_id === s.step_type)?.category ?? 'process',
          status: s.status,
        },
      })),
    )
    setEdges(
      wp.edges.map((e) => ({
        id: e.id,
        source: e.source_step_id,
        target: e.target_step_id,
        animated: false,
        style: { stroke: 'rgba(253,3,99,0.55)' },
      })),
    )
  }, [catalog, setEdges, setNodes])

  useEffect(() => {
    void (async () => {
      setCatalog(await flowApi.catalog())
      await refreshList()
    })()
  }, [refreshList])

  useEffect(() => {
    if (catalog.length && workpapers.length && !active) {
      void loadWorkpaper(workpapers[0].id)
    }
  }, [catalog, workpapers, active, loadWorkpaper])

  const spec = useMemo(
    () => (selected ? catalog.find((c) => c.type_id === active?.steps.find((s) => s.id === selected)?.step_type) : undefined),
    [catalog, selected, active],
  )

  const onSelectNode = useCallback(
    async (node: Node) => {
      setSelected(node.id)
      const step = active?.steps.find((s) => s.id === node.id)
      setConfigDraft(JSON.stringify(step?.config ?? {}, null, 2))
      setOutput(null)
      if (active && step && step.status === 'done') {
        try {
          const data = await flowApi.output(active.id, step.id)
          setOutput(data)
        } catch {
          setOutput(null)
        }
      }
    },
    [active],
  )

  const onConnect = useCallback(
    async (connection: Connection) => {
      if (!active || !connection.source || !connection.target) return
      setBusy(true)
      try {
        const edge = await flowApi.addEdge(active.id, {
          source_step_id: connection.source,
          target_step_id: connection.target,
        })
        setEdges((eds) => rfAddEdge({ ...connection, id: edge.id }, eds))
        setMessage('Connected')
      } catch (error) {
        setMessage((error as Error).message)
      } finally {
        setBusy(false)
      }
    },
    [active, setEdges],
  )

  const onNodeDragStop = useCallback(
    async (_event: unknown, node: Node) => {
      if (!active) return
      try {
        await flowApi.patchStep(active.id, node.id, {
          position_x: node.position.x,
          position_y: node.position.y,
        })
      } catch {
        /* position persistence is best-effort */
      }
    },
    [active],
  )

  const saveConfig = useCallback(async () => {
    if (!active || !selected) return
    setBusy(true)
    try {
      const parsed = JSON.parse(configDraft) as Record<string, unknown>
      const result = await flowApi.patchStep(active.id, selected, { config: parsed })
      setMessage(`Saved — ${result.stale_downstream.length} downstream node(s) marked stale`)
      await loadWorkpaper(active.id)
    } catch (error) {
      setMessage((error as Error).message)
    } finally {
      setBusy(false)
    }
  }, [active, configDraft, loadWorkpaper, selected])

  const addNode = useCallback(
    async (stepType: string) => {
      if (!active) return
      setBusy(true)
      try {
        const defaults: Record<string, unknown> = {}
        if (stepType === 'load_excel') defaults.file_ref = 'demo-sales.xlsx'
        if (stepType === 'filter_rows') defaults.conditions = []
        if (stepType === 'aggregate') {
          defaults.group_by = []
          defaults.aggregations = []
        }
        const step = await flowApi.addStep(active.id, {
          step_type: stepType,
          name: catalog.find((c) => c.type_id === stepType)?.display_name ?? stepType,
          config: defaults,
          position_x: 120 + active.steps.length * 60,
          position_y: 420,
        })
        await loadWorkpaper(active.id)
        setSelected(step.id)
      } catch (error) {
        setMessage((error as Error).message)
      } finally {
        setBusy(false)
      }
    },
    [active, catalog, loadWorkpaper],
  )

  const runAll = useCallback(async () => {
    if (!active) return
    setBusy(true)
    setMessage('Running…')
    try {
      const result = await flowApi.run(active.id, false)
      setMessage(`${result.status}: ${result.ran} ran, ${result.skipped} skipped`)
      await loadWorkpaper(active.id)
      await refreshList()
    } catch (error) {
      setMessage((error as Error).message)
    } finally {
      setBusy(false)
    }
  }, [active, loadWorkpaper, refreshList])

  const createDemo = useCallback(async () => {
    setBusy(true)
    try {
      const created = await flowApi.createDemo()
      await refreshList()
      await loadWorkpaper(created.id)
      setMessage('Demo workflow created — press Run')
    } catch (error) {
      setMessage((error as Error).message)
    } finally {
      setBusy(false)
    }
  }, [loadWorkpaper, refreshList])

  const upload = useCallback(
    async (file: File) => {
      if (!active) return
      setBusy(true)
      try {
        const result = await flowApi.upload(active.id, file)
        const sheet = result.sheets[0]
        setMessage(`Uploaded ${result.file_ref} — sheet "${sheet?.name}" ${sheet?.rows} rows`)
      } catch (error) {
        setMessage((error as Error).message)
      } finally {
        setBusy(false)
      }
    },
    [active],
  )

  return (
    <div style={{ display: 'grid', gridTemplateColumns: '210px 1fr 320px', gap: 14, height: 'calc(100vh - 130px)' }}>
      {/* ── workpapers + node palette ── */}
      <div className="card" style={{ overflowY: 'auto' }}>
        <div className="row" style={{ justifyContent: 'space-between', marginBottom: 8 }}>
          <h2 style={{ margin: 0 }}>Flows</h2>
          <button className="btn ghost" style={{ padding: '4px 8px' }} onClick={createDemo} disabled={busy}>
            demo
          </button>
        </div>
        {workpapers.map((wp) => (
          <button
            key={wp.id}
            className="nav-item"
            style={{ width: '100%', textAlign: 'left', background: active?.id === wp.id ? 'var(--ink-800)' : 'transparent', border: 'none', cursor: 'pointer' }}
            onClick={() => void loadWorkpaper(wp.id)}
          >
            <span className="nav-dot" /> {wp.name}
          </button>
        ))}

        <h2 style={{ margin: '16px 0 8px' }}>Nodes</h2>
        {catalog.map((item) => (
          <button
            key={item.type_id}
            onClick={() => void addNode(item.type_id)}
            disabled={busy || !active}
            title={item.description}
            style={{
              display: 'block', width: '100%', textAlign: 'left', marginBottom: 4,
              background: 'var(--ink-800)', color: 'var(--text)', border: '1px solid rgba(255,255,255,0.08)',
              borderRadius: 8, padding: '6px 8px', fontSize: 11, cursor: 'pointer',
            }}
          >
            {item.display_name}
          </button>
        ))}
      </div>

      {/* ── canvas ── */}
      <div className="card" style={{ padding: 0, position: 'relative', overflow: 'hidden' }}>
        <div className="row" style={{ padding: 10, borderBottom: '1px solid rgba(255,255,255,0.07)' }}>
          <button className="btn" onClick={runAll} disabled={busy || !active}>▶ Run</button>
          <button className="btn ghost" onClick={() => active && flowApi.run(active.id, true).then(() => loadWorkpaper(active.id))} disabled={busy || !active}>
            force
          </button>
          <label className="btn ghost" style={{ cursor: 'pointer' }}>
            Upload xlsx
            <input
              type="file"
              accept=".xlsx,.xlsm,.csv"
              style={{ display: 'none' }}
              onChange={(event) => {
                const file = event.target.files?.[0]
                if (file) void upload(file)
              }}
            />
          </label>
          {active && (
            <a className="btn ghost" href={flowApi.exportUrl(active.id)}>Export xlsx</a>
          )}
          <a className="btn ghost" href={flowApi.demoWorkbookUrl}>Demo workbook</a>
          {message && <span className="muted" style={{ marginLeft: 'auto' }}>{message}</span>}
        </div>

        <div style={{ height: 'calc(100% - 48px)' }}>
          <ReactFlow
            nodes={nodes}
            edges={edges}
            nodeTypes={nodeTypes}
            onNodesChange={onNodesChange}
            onEdgesChange={onEdgesChange}
            onConnect={onConnect}
            onNodeClick={(_e, node) => void onSelectNode(node)}
            onNodeDragStop={onNodeDragStop}
            fitView
            proOptions={{ hideAttribution: true }}
            style={{ background: 'var(--ink-900)' }}
          >
            <Background color="#2a3a5c" gap={18} />
            <Controls />
            <MiniMap pannable zoomable style={{ background: 'var(--ink-800)' }} />
          </ReactFlow>
        </div>
      </div>

      {/* ── inspector ── */}
      <div className="card" style={{ overflowY: 'auto' }}>
        {!selected && <p className="muted">Select a node to edit its config and see its output.</p>}

        {selected && (
          <>
            <h2 style={{ marginTop: 0 }}>{spec?.display_name ?? 'Node'}</h2>
            <p className="muted" style={{ fontSize: 11 }}>{spec?.description}</p>

            <label className="muted" style={{ fontSize: 11, display: 'block', margin: '10px 0 4px' }}>
              Config (JSON)
            </label>
            <textarea
              value={configDraft}
              onChange={(event) => setConfigDraft(event.target.value)}
              rows={12}
              spellCheck={false}
              style={{
                width: '100%', fontFamily: 'var(--mono)', fontSize: 11,
                background: 'var(--ink-900)', color: 'var(--text)',
                border: '1px solid rgba(255,255,255,0.14)', borderRadius: 8, padding: 8,
              }}
            />
            <div className="row" style={{ marginTop: 8 }}>
              <button className="btn" onClick={saveConfig} disabled={busy}>Save</button>
              <span className="muted" style={{ fontSize: 10 }}>saving marks downstream stale</span>
            </div>

            {output && output.columns.length > 0 && (
              <div style={{ marginTop: 16 }}>
                <h2>Output — {output.row_count} rows</h2>
                <div style={{ overflowX: 'auto', maxHeight: 240 }}>
                  <table>
                    <thead>
                      <tr>{output.columns.map((c) => <th key={c}>{c}</th>)}</tr>
                    </thead>
                    <tbody>
                      {output.rows.slice(0, 12).map((row, i) => (
                        <tr key={i}>
                          {output.columns.map((c) => <td key={c}>{String(row[c] ?? '')}</td>)}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                {output.truncated && <p className="muted">showing first 12 of {output.row_count}</p>}
              </div>
            )}
          </>
        )}
      </div>
    </div>
  )
}
