import { useEffect, useMemo, useRef, useState } from 'react'
import type { ColumnMeta } from './api'

/**
 * The spreadsheet grid itself — Excel column letters, row numbers, typed cells.
 * Extracted so the step-output view and the workbook view share one renderer.
 */

function columnLetter(index: number): string {
  let n = index
  let label = ''
  while (n >= 0) {
    label = String.fromCharCode(65 + (n % 26)) + label
    n = Math.floor(n / 26) - 1
  }
  return label
}

function format(value: unknown, type: string) {
  if (value === null || value === undefined || value === '') {
    return { text: '', align: type === 'number' ? ('right' as const) : ('left' as const), dim: true }
  }
  if (type === 'number') {
    const num = typeof value === 'number' ? value : Number(String(value).replace(/,/g, ''))
    if (!Number.isNaN(num)) {
      return {
        text: Number.isInteger(num)
          ? num.toLocaleString('en-US')
          : num.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 }),
        align: 'right' as const,
        dim: false,
      }
    }
  }
  return { text: String(value), align: 'left' as const, dim: false }
}

export default function SheetGrid({
  columns,
  rows,
  total,
  offset,
  limit,
  onPage,
  onLimit,
  pageSizes = [100, 200, 500, 1000],
}: {
  columns: ColumnMeta[]
  rows: Record<string, unknown>[]
  total: number
  offset: number
  limit: number
  onPage: (offset: number) => void
  onLimit?: (limit: number) => void
  pageSizes?: number[]
}) {
  const page = Math.floor(offset / limit) + 1
  const pages = Math.max(1, Math.ceil(total / limit))

  // Measure instead of trusting nested-flex percentage heights: the grid must
  // fill exactly the space above the pager, at any pane size.
  const rootRef = useRef<HTMLDivElement | null>(null)
  const pagerRef = useRef<HTMLDivElement | null>(null)
  const [scrollerHeight, setScrollerHeight] = useState(200)

  useEffect(() => {
    const root = rootRef.current
    if (!root || typeof ResizeObserver === 'undefined') return
    const measure = () => {
      const pager = pagerRef.current?.getBoundingClientRect().height ?? 28
      const available = root.getBoundingClientRect().height - pager - 6
      setScrollerHeight(Math.max(80, Math.round(available)))
    }
    measure()
    const observer = new ResizeObserver(measure)
    observer.observe(root)
    return () => observer.disconnect()
  }, [])

  const tsv = useMemo(() => {
    const head = columns.map((c) => c.name).join('\t')
    const body = rows.map((r) => columns.map((c) => String(r[c.name] ?? '')).join('\t')).join('\n')
    return `${head}\n${body}`
  }, [columns, rows])

  return (
    <div ref={rootRef} style={{ display: 'flex', flexDirection: 'column', flex: '1 1 0', height: 0, minHeight: 0 }}>
      <div
        style={{
          overflow: 'auto',
          height: scrollerHeight,
          flex: '0 0 auto',
          border: '1px solid rgba(255,255,255,0.10)',
          borderRadius: 8,
          background: 'var(--ink-900)',
        }}
      >
        <table style={{ borderCollapse: 'separate', borderSpacing: 0, fontSize: 11.5, width: 'max-content', minWidth: '100%' }}>
          <thead>
            <tr>
              <th
                style={{
                  position: 'sticky', left: 0, top: 0, zIndex: 3, width: 40, minWidth: 40,
                  background: 'var(--ink-700)',
                  borderRight: '1px solid rgba(255,255,255,0.12)',
                  borderBottom: '1px solid rgba(255,255,255,0.12)',
                }}
              />
              {columns.map((col, i) => (
                <th
                  key={`letter-${col.name}`}
                  style={{
                    position: 'sticky', top: 0, zIndex: 2, background: 'var(--ink-700)',
                    color: 'var(--text-dim)', fontWeight: 500, fontSize: 9.5, padding: '2px 8px',
                    borderBottom: '1px solid rgba(255,255,255,0.12)',
                    borderRight: '1px solid rgba(255,255,255,0.06)',
                    textAlign: 'center', minWidth: 90,
                  }}
                >
                  {columnLetter(i)}
                </th>
              ))}
            </tr>
            <tr>
              <th
                style={{
                  position: 'sticky', left: 0, top: 24, zIndex: 3, width: 40, minWidth: 40,
                  background: 'var(--ink-800)',
                  borderRight: '1px solid rgba(255,255,255,0.12)',
                  borderBottom: '1px solid rgba(255,255,255,0.14)',
                }}
              />
              {columns.map((col) => (
                <th
                  key={col.name}
                  style={{
                    position: 'sticky', top: 24, zIndex: 2, background: 'var(--ink-800)',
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
            {rows.map((row, rowIndex) => (
              <tr key={rowIndex} style={{ background: rowIndex % 2 ? 'rgba(255,255,255,0.018)' : 'transparent' }}>
                <td
                  style={{
                    position: 'sticky', left: 0, zIndex: 1, background: 'var(--ink-800)',
                    color: 'var(--text-dim)', textAlign: 'right', padding: '3px 6px', fontSize: 10,
                    borderRight: '1px solid rgba(255,255,255,0.12)',
                    borderBottom: '1px solid rgba(255,255,255,0.05)',
                    fontVariantNumeric: 'tabular-nums',
                  }}
                >
                  {offset + rowIndex + 1}
                </td>
                {columns.map((col) => {
                  const cell = format(row[col.name], col.type)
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
                        whiteSpace: 'nowrap', maxWidth: 320, overflow: 'hidden', textOverflow: 'ellipsis',
                      }}
                    >
                      {cell.text || '\u00a0'}
                    </td>
                  )
                })}
              </tr>
            ))}
            {rows.length === 0 && (
              <tr>
                <td colSpan={columns.length + 1} className="muted" style={{ padding: 12 }}>
                  No rows.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      <div ref={pagerRef} className="row" style={{ marginTop: 6, justifyContent: 'space-between', flex: '0 0 auto' }}>
        <div className="row">
          <button
            className="btn ghost"
            style={{ padding: '2px 8px' }}
            disabled={offset === 0}
            onClick={() => onPage(Math.max(0, offset - limit))}
          >
            ‹ prev
          </button>
          <span className="muted" style={{ fontSize: 11 }}>
            rows {total === 0 ? 0 : offset + 1}–{Math.min(offset + limit, total)} of {total.toLocaleString()}
            {' · '}page {page}/{pages}
          </span>
          <button
            className="btn ghost"
            style={{ padding: '2px 8px' }}
            disabled={offset + limit >= total}
            onClick={() => onPage(offset + limit)}
          >
            next ›
          </button>
        </div>
        <div className="row" style={{ gap: 6 }}>
          {onLimit && (
            <select
              value={limit}
              onChange={(event) => onLimit(Number(event.target.value))}
              style={{ fontSize: 11, padding: '1px 4px' }}
              title="Rows per page"
            >
              {pageSizes.map((size) => (
                <option key={size} value={size}>{size} / page</option>
              ))}
            </select>
          )}
          <button
            className="btn ghost"
            style={{ padding: '2px 8px', fontSize: 11 }}
            onClick={() => void navigator.clipboard.writeText(tsv)}
          >
            copy as TSV
          </button>
        </div>
      </div>
    </div>
  )
}
