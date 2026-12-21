import { Handle, Position, type NodeProps } from 'reactflow'

const CATEGORY_COLOUR: Record<string, string> = {
  input: '#9c1057',
  process: '#6b1650',
  calculate: '#cc095d',
  validate: '#3b1d4a',
  output: '#fd0363',
}

const STATUS_LABEL: Record<string, { text: string; colour: string }> = {
  pending: { text: 'not run', colour: 'var(--text-dim)' },
  done: { text: 'done', colour: 'var(--ok)' },
  stale: { text: 'stale', colour: 'var(--warn)' },
  error: { text: 'error', colour: '#ff5c72' },
}

export default function StepNode({ data, selected }: NodeProps) {
  const status = STATUS_LABEL[data.status as string] ?? STATUS_LABEL.pending
  const accent = CATEGORY_COLOUR[data.category as string] ?? '#6b1650'

  return (
    <div
      style={{
        minWidth: 190,
        borderRadius: 12,
        background: 'var(--ink-700)',
        border: `1px solid ${selected ? 'var(--accent)' : 'rgba(255,255,255,0.10)'}`,
        borderLeft: `3px solid ${accent}`,
        boxShadow: selected ? '0 0 0 3px rgba(253,3,99,0.18)' : 'none',
        padding: '10px 12px',
      }}
    >
      <Handle type="target" position={Position.Left} style={{ background: accent }} />
      <div style={{ fontSize: 10, letterSpacing: '0.08em', textTransform: 'uppercase', color: 'var(--text-dim)' }}>
        {data.category}
      </div>
      <div style={{ fontWeight: 600, fontSize: 13, margin: '2px 0 4px' }}>{data.label}</div>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
        <code style={{ fontSize: 10, color: 'var(--text-dim)' }}>{data.stepType}</code>
        <span style={{ fontSize: 10, color: status.colour }}>● {status.text}</span>
      </div>
      {typeof data.rows === 'number' && data.rows > 0 && (
        <div style={{ fontSize: 10, color: 'var(--text-dim)', marginTop: 3 }}>{data.rows} rows</div>
      )}
      <Handle type="source" position={Position.Right} style={{ background: accent }} />
    </div>
  )
}
