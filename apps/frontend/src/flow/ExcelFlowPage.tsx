import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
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
import ExcelPreview from './ExcelPreview'
import StepNode from './StepNode'

const nodeTypes = { step: StepNode }

export default function ExcelFlowPage() {
  const [workpapers, setWorkpapers] = useState<WorkpaperSummary[]>([])
  const [active, setActive] = useState<Workpaper | null>(null)
  const [catalog, setCatalog] = useState<StepTypeSpec[]>([])
  const [selected, setSelected] = useState<string | null>(null)
  const [configDraft, setConfigDraft] = useState('')
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState<string | null>(null)

  const [nodes, setNodes, onNodesChange] = useNodesState([])
  const [edges, setEdges, onEdgesChange] = useEdgesState([])

  // Split between canvas and spreadsheet preview. Users managing multi-sheet
  // workbooks need the grid big; the canvas still needs to stay visible.
  // Canvas height in px (deterministic — % flex-basis does not resolve reliably
  // inside a stretched grid cell). The preview takes the rest.
  const [canvasPx, setCanvasPx] = useState(240)
  const [dragging, setDragging] = useState(false)
  const splitRef = useRef<HTMLDivElement | null>(null)

  // On small screens a fixed 240px canvas can eat the whole card. Clamp it to
  // 45% of the available height whenever the container resizes.
  useEffect(() => {
    const box = splitRef.current
    if (!box || typeof ResizeObserver === 'undefined') return
    const clamp = () => {
      const available = box.getBoundingClientRect().height
      const max = Math.max(120, Math.round(available * 0.5))
      setCanvasPx((px) => Math.min(px, max))
    }
    clamp()
    const observer = new ResizeObserver(clamp)
    observer.observe(box)
    return () => observer.disconnect()
  }, [])

  useEffect(() => {
    if (!dragging) return
    const onMove = (event: MouseEvent) => {
      const box = splitRef.current?.getBoundingClientRect()
      if (!box) return
      const next = event.clientY - box.top - 44 // toolbar height
      setCanvasPx(Math.min(Math.max(120, next), Math.max(200, box.height - 200)))
    }
    const onUp = () => setDragging(false)
    window.addEventListener('mousemove', onMove)
    window.addEventListener('mouseup', onUp)
    return () => {
      window.removeEventListener('mousemove', onMove)
      window.removeEventListener('mouseup', onUp)
    }
  }, [dragging])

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
    (node: Node) => {
      setSelected(node.id)
      const step = active?.steps.find((s) => s.id === node.id)
      setConfigDraft(JSON.stringify(step?.config ?? {}, null, 2))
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
      <div
        ref={splitRef}
        className="card"
        style={{
          padding: 0, position: 'relative', overflow: 'hidden',
          display: 'flex', flexDirection: 'column', height: '100%', minHeight: 0,
        }}
      >
        <div
          style={{
            display: 'flex', alignItems: 'center', gap: 6,
            padding: '4px 8px', flex: '0 0 auto',
            borderBottom: '1px solid rgba(255,255,255,0.07)',
            flexWrap: 'nowrap', overflow: 'hidden',
          }}
        >
          <button className="btn" onClick={runAll} disabled={busy || !active} style={{ padding: '5px 12px' }}>▶ Run</button>
          <button className="btn ghost" onClick={() => active && flowApi.run(active.id, true).then(() => loadWorkpaper(active.id))} disabled={busy || !active}>
            ⟳
          </button>
          <label className="btn ghost" style={{ cursor: 'pointer' }}>
            ⬆ xlsx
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
            <a className="btn ghost" href={flowApi.exportUrl(active.id)}>⬇ xlsx</a>
          )}
          <a className="btn ghost" href={flowApi.demoWorkbookUrl}>demo file</a>
          <span style={{ width: 1, height: 18, background: 'rgba(255,255,255,0.12)', margin: '0 4px' }} />
          <button
            className="btn ghost"
            title="Make the spreadsheet bigger"
            style={{ padding: '4px 8px' }}
            onClick={() => setCanvasPx((px) => Math.max(120, px - 120))}
          >
            ⤢ preview
          </button>
          <button
            className="btn ghost"
            title="Reset split"
            style={{ padding: '4px 8px' }}
            onClick={() => setCanvasPx(240)}
          >
            ⇕
          </button>
          <button
            className="btn ghost"
            title="Focus the spreadsheet (collapse the canvas)"
            style={{ padding: '4px 8px' }}
            onClick={() => setCanvasPx((px) => (px <= 130 ? 240 : 120))}
          >
            {canvasPx <= 130 ? '⇱ canvas' : '⛶ grid'}
          </button>
          {message && <span className="muted" style={{ marginLeft: 'auto' }}>{message}</span>}
        </div>

        <div
          style={{
            flex: selected ? '0 0 auto' : '1 1 auto',
            height: selected ? canvasPx : undefined,
            minHeight: 120,
            transition: dragging ? 'none' : 'height 0.15s ease',
          }}
        >
          <ReactFlow
            nodes={nodes}
            edges={edges}
            nodeTypes={nodeTypes}
            onNodesChange={onNodesChange}
            onEdgesChange={onEdgesChange}
            onConnect={onConnect}
            onNodeClick={(_e, node) => onSelectNode(node)}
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

        {selected && active && (
          <div
            onMouseDown={() => setDragging(true)}
            title="Drag to resize the preview"
            style={{
              height: 8,
              cursor: 'row-resize',
              background: dragging ? 'var(--accent)' : 'rgba(255,255,255,0.07)',
              borderTop: '1px solid rgba(0,0,0,0.35)',
              flex: '0 0 auto',
              position: 'relative',
            }}
          >
            <div style={{ position: 'absolute', left: '50%', top: 2, width: 46, height: 3, marginLeft: -23, borderRadius: 2, background: 'rgba(255,255,255,0.28)' }} />
          </div>
        )}

        {selected && active && (
          <div
            style={{
              flex: '1 1 auto',
              minHeight: 0,
              overflow: 'hidden',
              padding: '0 12px 10px',
              background: 'var(--ink-800)',
              display: 'flex',
              flexDirection: 'column',
              position: 'relative',
            }}
          >
            <ExcelPreview
              wpId={active.id}
              stepId={selected}
              stepName={active.steps.find((s) => s.id === selected)?.name ?? 'Node'}
            />
          </div>
        )}
      </div>

      {/* ── inspector ── */}
      <div className="card" style={{ overflowY: 'auto' }}>
        {!selected && <p className="muted">Select a node to edit its config. Its spreadsheet preview opens under the canvas.</p>}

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

          </>
        )}
      </div>
    </div>
  )
}
