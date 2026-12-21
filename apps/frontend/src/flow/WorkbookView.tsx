import { useCallback, useEffect, useState } from 'react'
import { flowApi, type WorkbookPayload } from './api'
import SheetGrid from './SheetGrid'

/**
 * Workbook view — the source .xlsx as a workbook, one tab per sheet.
 *
 * Cross-sheet flows (Sales + Targets + Products) are the normal case, so the
 * preview needs sheet tabs with row counts, not a single flattened table.
 */
export default function WorkbookView({ wpId, fileRef }: { wpId: string; fileRef?: string }) {
  const [data, setData] = useState<WorkbookPayload | null>(null)
  const [error, setError] = useState<string | null>(null)

  const load = useCallback(
    async (nextSheet: string | undefined, nextOffset: number) => {
      setError(null)
      try {
        setData(
          await flowApi.workbook(wpId, {
            fileRef,
            sheet: nextSheet,
            offset: nextOffset,
            limit: 200,
          }),
        )
      } catch (err) {
        setError((err as Error).message)
      }
    },
    [fileRef, wpId],
  )

  useEffect(() => {
    void load(undefined, 0)
  }, [load])

  if (error) return <p className="muted">{error}</p>
  if (!data) return <p className="muted">Loading workbook…</p>

  return (
    <div style={{ display: 'flex', flexDirection: 'column', flex: '1 1 0', height: 0, minHeight: 0 }}>
      {/* sheet tabs */}
      <div className="row" style={{ marginBottom: 6, gap: 4 }}>
        <span className="chip" style={{ fontFamily: 'var(--mono)' }}>{data.file_ref}</span>
        {data.sheets.map((s) => (
          <button
            key={s.name}
            className={s.name === data.active ? 'btn' : 'btn ghost'}
            style={{ padding: '3px 10px', fontSize: 11 }}
            onClick={() => {
              void load(s.name, 0)
            }}
          >
            {s.name}
            <span style={{ opacity: 0.65, marginLeft: 5 }}>{s.rows}</span>
          </button>
        ))}
      </div>

      <div style={{ flex: '1 1 0', height: 0, minHeight: 0, display: 'flex', flexDirection: 'column' }}>
      <SheetGrid
        columns={data.column_meta}
        rows={data.rows}
        total={data.total}
        offset={data.offset}
        limit={data.limit}
        onPage={(next) => void load(data.active, next)}
      />
      </div>
    </div>
  )
}
