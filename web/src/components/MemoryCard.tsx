import React from 'react'
import type { Memory } from '../api'

const TYPE_COLORS: Record<string, string> = {
  task:       'bg-purple-900 text-purple-200',
  decision:   'bg-orange-900 text-orange-200',
  fact:       'bg-slate-700 text-slate-200',
  event:      'bg-pink-900 text-pink-200',
  preference: 'bg-yellow-900 text-yellow-200',
  project:    'bg-green-900 text-green-200',
  person:     'bg-blue-900 text-blue-200',
  goal:       'bg-teal-900 text-teal-200',
  style:      'bg-slate-600 text-slate-200',
  note:       'bg-slate-700 text-slate-200',
}

interface Props {
  memory: Memory
  onApprove?: () => void
  onReject?: () => void
  onDelete?: () => void
}

export default function MemoryCard({ memory, onApprove, onReject, onDelete }: Props) {
  const typeClass = TYPE_COLORS[memory.type] ?? 'bg-slate-700 text-slate-200'
  const confPct = Math.round(memory.confidence * 100)

  return (
    <div className="bg-zara-surface border border-zara-border rounded-xl p-4 space-y-2">
      <div className="flex items-start gap-2 flex-wrap">
        <span className={`text-xs font-semibold px-2 py-0.5 rounded-full ${typeClass}`}>
          {memory.type}
        </span>
        <span className={`text-xs px-2 py-0.5 rounded-full font-medium
          ${memory.status === 'pending' ? 'bg-yellow-800 text-yellow-200'
            : memory.status === 'approved' ? 'bg-green-900 text-green-200'
            : 'bg-red-900 text-red-200'}`}>
          {memory.status}
        </span>
        <span className="ml-auto text-xs text-zara-muted">{confPct}% confidence</span>
      </div>

      {/* Confidence bar */}
      <div className="h-1 bg-zara-border rounded-full overflow-hidden">
        <div
          className="h-full bg-zara-accent rounded-full"
          style={{ width: `${confPct}%` }}
        />
      </div>

      <p className="text-sm text-slate-200 line-clamp-3">{memory.text}</p>

      {memory.links.length > 0 && (
        <div className="flex flex-wrap gap-1">
          {memory.links.map(l => (
            <span key={l} className="text-xs bg-zara-border text-zara-muted rounded px-1.5 py-0.5">
              [[{l}]]
            </span>
          ))}
        </div>
      )}

      {memory.created_at && (
        <p className="text-xs text-zara-muted">{memory.created_at.slice(0, 10)}</p>
      )}

      {(onApprove || onReject || onDelete) && (
        <div className="flex gap-2 pt-1">
          {onApprove && (
            <button
              onClick={onApprove}
              className="flex-1 text-xs py-1.5 rounded-lg bg-green-700 hover:bg-green-600 text-white transition-colors"
            >
              Approve
            </button>
          )}
          {onReject && (
            <button
              onClick={onReject}
              className="flex-1 text-xs py-1.5 rounded-lg bg-red-800 hover:bg-red-700 text-white transition-colors"
            >
              Reject
            </button>
          )}
          {onDelete && (
            <button
              onClick={onDelete}
              className="px-3 text-xs py-1.5 rounded-lg bg-zara-border hover:bg-red-900 text-zara-muted transition-colors"
            >
              Delete
            </button>
          )}
        </div>
      )}
    </div>
  )
}
