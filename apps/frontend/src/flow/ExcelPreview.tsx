import { useCallback, useEffect, useMemo, useState } from 'react'
import { flowApi, type StepOutputPayload } from './api'

/**
 * Spreadsheet-style preview of a node's output.
 *
 * Deliberately looks like Excel (A/B/C headers, row numbers, right-aligned
 * numerics) because that is the mental model users bring to the data. A generic
 * HTML table makes them re-read every column to work out what it is.
 */

const PAGE_SIZES = [25, 50, 100, 250]

function columnLetter(index: number): string {
  let n = index
  let label = ''
  while (n >= 0) {
    label = String.fromCharCode(65 + (n % 26)) + label
    n = Math.floor(n / 26) - 1
  }
  return label
}

function formatCell(value: unknown, type: string): { text: string; align: 'left' | 'right'; dim: boolean } {
  if (value === null || value === undefined || value === '') {
    return { text: '', align: type === 'number' ? 'right' : 'left', dim: true }
  }
  if (type === 'number') {
    const num = typeof value === 'number' ? value : Number(String(value).replace(/,/g, ''))
    if (!Number.isNaN(num)) {
      const isInt = Number.isInteger(num)
      return {
        text: isInt ? num.toLocaleString('en-US') : num.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 }),
        align: 'right',
        dim: false,
      }
    }
  }
  return { text: String(value), align: 'left', dim: false }
}

export default function ExcelPreview({ wpId, stepId, stepName }: { wpId: string; stepId: string; stepName: string }) {
  const [data, setData] = useState<StepOutputPayload | null>(null)
  const [outputKey, setOutputKey] = useState<string | undefined>(undefined)
  const [offset, setOffset] = useState(0)
  const [limit, setLimit] = useState(50)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [copied, setCopied] = useState(false)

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
    setOffset(0)
    void load(undefined, 0, limit)
  }, [stepId, load, limit])

  const columns = data?.column_meta ?? []
  const total = data?.total ?? 0
  const page = Math.floor(offset / limit) + 1
  const pages = Math.max(1, Math.ceil(total / limit))
  const isTabular = (data?.data_type ?? 'table') === 'table'

  const tabularText = useMemo(() => {
    if (!data) return ''
    const head = data.columns.join('\t')
    const body = data.rows.map((r) => data.columns.map((c) => String(r[c] ?? '')).join('\t')).join('\n')
    return `${head}\n${body}`
  }, [data])

  if (error) {
    return (
      <div className="card" style={{ marginTop: 14 }}>
        <h2>Output</h2>
        <p className="muted">{error}</p>
      </div>
    )
  }

  if (!data) {
    return (
      <div className="card" style={{ marginTop: 14 }}>
        <h2>Output</h2>
        <p className="muted">{loading ? 'Loading…' : 'No output yet — run this node.'}</p>
      </div>
    )
  }

  if (data.outputs.length === 0) {
    return (
      <div className="card" style={{ marginTop: 14 }}>
        <h2>Output</h2>
        <p className="muted">This node has not produced output yet ({data.status}).</p>
      </div>
    )
  }

  return (
    <div style={{ marginTop: 14 }}>
      <div className="row" style={{ justifyContent: 'space-between', marginBottom: 6 }}>
        <h2 style={{ margin: 0 }}>Output</h2>
        <span className="chip">
          {total.toLocaleString()} row{total === 1 ? '' : 's'}
          {data.columns.length ? ` × ${data.columns.length} col` : ''}
        </span>
      </div>

      {/* output ports (validate emits data + report) */}
      {data.outputs.length > 1 && (
        <div className="row" style={{ marginBottom: 6 }}>
          {data.outputs.map((port) => (
            <button
              key={port.key}
              className={outputKey === port.key || (!outputKey && port.key === data.active_key) ? 'btn' : 'btn ghost'}
              style={{ padding: '3px 10px', fontSize: 11 }}
              onClick={() => {
                setOutputKey(port.key)
                setOffset(0)
                void load(port.key, 0, limit)
              }}
            >
              {port.key} · {port.rows}
            </button>
          ))}
        </div>
      )}

      {!isTabular && (
        <div className="card">
          <p className="muted">{data.data_type} output</p>
          <pre style={{ maxHeight: 220 }}>{JSON.stringify(data.non_tabular, null, 2)}</pre>
        </div>
      )}

      {isTabular && (
        <>
          <div
            style={{
              overflow: 'auto',
              maxHeight: 340,
              border: '1px solid rgba(255,255,255,0.10)',
              borderRadius: 8,
              background: 'var(--ink-900)',
            }}
          >
            <table style={{ borderCollapse: 'separate', borderSpacing: 0, fontSize: 11.5, width: 'max-content', minWidth: '100%' }}>
              <thead>
                {/* Excel column letters */}
                <tr>
                  <th
                    style={{
                      position: 'sticky', left: 0, top: 0, zIndex: 3,
                      background: 'var(--ink-700)', width: 38, minWidth: 38,
                      borderRight: '1px solid rgba(255,255,255,0.12)',
                      borderBottom: '1px solid rgba(255,255,255,0.12)',
                    }}
                  />
                  {columns.map((col, i) => (
                    <th
                      key={`letter-${col.name}`}
                      style={{
                        position: 'sticky', top: 0, zIndex: 2,
                        background: 'var(--ink-700)', color: 'var(--text-dim)',
                        fontWeight: 500, fontSize: 9.5, padding: '2px 8px',
                        borderBottom: '1px solid rgba(255,255,255,0.12)',
                        borderRight: '1px solid rgba(255,255,255,0.06)',
                        textAlign: 'center', minWidth: 84,
                      }}
                    >
                      {columnLetter(i)}
                    </th>
                  ))}
                </tr>
                {/* column names + type */}
                <tr>
                  <th
                    style={{
                      position: 'sticky', left: 0, top: 22, zIndex: 3,
                      background: 'var(--ink-800)', width: 38, minWidth: 38,
                      borderRight: '1px solid rgba(255,255,255,0.12)',
                      borderBottom: '1px solid rgba(255,255,255,0.14)',
                    }}
                  />
                  {columns.map((col) => (
                    <th
                      key={col.name}
                      style={{
                        position: 'sticky', top: 22, zIndex: 2,
                        background: 'var(--ink-800)',
                        textAlign: col.type === 'number' ? 'right' : 'left',
                        padding: '5px 8px', fontWeight: 600, fontSize: 11,
                        borderBottom: '1px solid rgba(255,255,255,0.14)',
                        borderRight: '1px solid rgba(255,255,255,0.06)',
                        whiteSpace: 'nowrap',
                      }}
                      title={`${col.name} (${col.type})`}
                    >
                      {col.name}
                      <span style={{ color: 'var(--text-dim)', fontWeight: 400, fontSize: 9, marginLeft: 4 }}>
                        {col.type === 'number' ? '#' : col.type === 'date' ? 'date' : ''}
                      </span>
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {data.rows.map((row, rowIndex) => (
                  <tr key={rowIndex} style={{ background: rowIndex % 2 ? 'rgba(255,255,255,0.018)' : 'transparent' }}>
                    <td
                      style={{
                        position: 'sticky', left: 0, zIndex: 1,
                        background: 'var(--ink-800)', color: 'var(--text-dim)',
                        textAlign: 'right', padding: '3px 6px', fontSize: 10,
                        borderRight: '1px solid rgba(255,255,255,0.12)',
                        borderBottom: '1px solid rgba(255,255,255,0.05)',
                        fontVariantNumeric: 'tabular-nums',
                      }}
                    >
                      {offset + rowIndex + 1}
                    </td>
                    {columns.map((col) => {
                      const cell = formatCell(row[col.name], col.type)
                      return (
                        <td
                          key={col.name}
                          style={{
                            padding: '3px 8px',
                            textAlign: cell.align,
                            fontVariantNumeric: col.type === 'number' ? 'tabular-nums' : 'normal',
                            color: cell.dim ? 'rgba(255,255,255,0.22)' : 'var(--text)',
                            borderRight: '1px solid rgba(255,255,255,0.05)',
                            borderBottom: '1px solid rgba(255,255,255,0.05)',
                            whiteSpace: 'nowrap',
                            maxWidth: 280,
                            overflow: 'hidden',
                            textOverflow: 'ellipsis',
                          }}
                        >
                          {cell.text || '\u00a0'}
                        </td>
                      )
                    })}
                  </tr>
                ))}
                {data.rows.length === 0 && (
                  <tr>
                    <td colSpan={columns.length + 1} style={{ padding: 12 }} className="muted">
                      No rows — an upstream filter may have removed everything.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>

          <div className="row" style={{ marginTop: 8, justifyContent: 'space-between' }}>
            <div className="row">
              <button
                className="btn ghost"
                style={{ padding: '3px 8px' }}
                disabled={offset === 0 || loading}
                onClick={() => {
                  const next = Math.max(0, offset - limit)
                  setOffset(next)
                  void load(outputKey, next, limit)
                }}
              >
                ‹ prev
              </button>
              <span className="muted" style={{ fontSize: 11 }}>
                rows {total === 0 ? 0 : offset + 1}–{Math.min(offset + limit, total)} of {total.toLocaleString()}
                {' · '}page {page}/{pages}
              </span>
              <button
                className="btn ghost"
                style={{ padding: '3px 8px' }}
                disabled={offset + limit >= total || loading}
                onClick={() => {
                  const next = offset + limit
                  setOffset(next)
                  void load(outputKey, next, limit)
                }}
              >
                next ›
              </button>
            </div>

            <div className="row">
              <select
                value={limit}
                onChange={(event) => {
                  const next = Number(event.target.value)
                  setLimit(next)
                  setOffset(0)
                  void load(outputKey, 0, next)
                }}
                style={{ fontSize: 11, padding: '3px 6px' }}
              >
                {PAGE_SIZES.map((size) => (
                  <option key={size} value={size}>
                    {size} / page
                  </option>
                ))}
              </select>
              <button
                className="btn ghost"
                style={{ padding: '3px 8px', fontSize: 11 }}
                onClick={() => {
                  void navigator.clipboard.writeText(tabularText)
                  setCopied(true)
                  window.setTimeout(() => setCopied(false), 1500)
                }}
              >
                {copied ? 'copied ✓' : 'copy as TSV'}
              </button>
            </div>
          </div>
          <p className="muted" style={{ fontSize: 10, marginTop: 4 }}>
            {stepName} · this is the data the next node receives
          </p>
        </>
      )}
    </div>
  )
}
