import { useCallback, useEffect, useState } from 'react'
import { flowApi, type StepOutputPayload } from './api'
import SheetGrid from './SheetGrid'
import WorkbookView from './WorkbookView'

/**
 * Preview pane for the selected node.
 *
 * Two views, because two questions get asked:
 *   "what did this node produce?"  -> Step output (per output port)
 *   "what is in my workbook?"      -> Workbook (per sheet tab)
 */

type Mode = 'step' | 'workbook'

export default function ExcelPreview({
  wpId,
  stepId,
  stepName,
}: {
  wpId: string
  stepId: string
  stepName: string
}) {
  const [mode, setMode] = useState<Mode>('step')
  const [data, setData] = useState<StepOutputPayload | null>(null)
  const [outputKey, setOutputKey] = useState<string | undefined>(undefined)
  const [limit, setLimit] = useState(200)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)

  const load = useCallback(
    async (key: string | undefined, nextOffset: number, nextLimit: number) => {
      setLoading(true)
      setError(null)
      try {
        setData(await flowApi.output(wpId, stepId, { outputKey: key, offset: nextOffset, limit: nextLimit }))
      } catch (err) {
        setError((err as Error).message)
        setData(null)
      } finally {
        setLoading(false)
      }
    },
    [stepId, wpId],
  )

  useEffect(() => {
    setOutputKey(undefined)
    void load(undefined, 0, limit)
  }, [stepId, load, limit])

  const isTabular = (data?.data_type ?? 'table') === 'table'

  return (
    <div
      style={{
        position: 'absolute', inset: 0, padding: '0 12px 10px',
        display: 'flex', flexDirection: 'column', minHeight: 0, overflow: 'hidden',
      }}
    >
      {/* header: mode switch + counts */}
      <div className="row" style={{ padding: '8px 0 6px', gap: 8 }}>
        <button
          className={mode === 'step' ? 'btn' : 'btn ghost'}
          style={{ padding: '3px 12px', fontSize: 11 }}
          onClick={() => setMode('step')}
        >
          Step output
        </button>
        <button
          className={mode === 'workbook' ? 'btn' : 'btn ghost'}
          style={{ padding: '3px 12px', fontSize: 11 }}
          onClick={() => setMode('workbook')}
        >
          Workbook
        </button>

        <span className="chip" style={{ marginLeft: 4 }}>
          {stepName}
        </span>

        {mode === 'step' && data && (
          <span className="chip">
            {data.total.toLocaleString()} rows
            {data.columns.length ? ` × ${data.columns.length} col` : ''}
          </span>
        )}
        {loading && <span className="muted" style={{ fontSize: 10 }}>loading…</span>}
      </div>

      {/* step-output ports */}
      {mode === 'step' && data && data.outputs.length > 1 && (
        <div className="row" style={{ gap: 4, marginBottom: 6 }}>
          {data.outputs.map((port) => (
            <button
              key={port.key}
              className={outputKey === port.key || (!outputKey && port.key === data.active_key) ? 'btn' : 'btn ghost'}
              style={{ padding: '2px 9px', fontSize: 11 }}
              onClick={() => {
                setOutputKey(port.key)
                void load(port.key, 0, limit)
              }}
            >
              {port.key} · {port.rows}
            </button>
          ))}
        </div>
      )}

      {/* body */}
      <div style={{ flex: '1 1 0', height: 0, minHeight: 0, display: 'flex', flexDirection: 'column' }}>
        {mode === 'workbook' && <WorkbookView wpId={wpId} />}

        {mode === 'step' && error && <p className="muted">{error}</p>}

        {mode === 'step' && !error && !data && (
          <p className="muted">{loading ? 'Loading…' : 'No output yet — run this node.'}</p>
        )}

        {mode === 'step' && data && data.outputs.length === 0 && (
          <p className="muted">This node has not produced output yet ({data.status}).</p>
        )}

        {mode === 'step' && data && data.outputs.length > 0 && !isTabular && (
          <pre style={{ maxHeight: '100%' }}>{JSON.stringify(data.non_tabular, null, 2)}</pre>
        )}

        {mode === 'step' && data && data.outputs.length > 0 && isTabular && (
          <SheetGrid
            columns={data.column_meta}
            rows={data.rows}
            total={data.total}
            offset={data.offset}
            limit={data.limit}
            onPage={(next) => void load(outputKey, next, limit)}
            onLimit={(next) => {
              setLimit(next)
              void load(outputKey, 0, next)
            }}
            pageSizes={[100, 200, 500, 1000]}
          />
        )}
      </div>
    </div>
  )
}
