import React from 'react'
import type { Source } from '../api'

interface Props {
  source: Source
}

export default function SourceBadge({ source }: Props) {
  return (
    <div className="text-xs bg-zara-border rounded-lg p-2 border border-zara-border/50">
      <div className="font-medium text-slate-300 truncate">{source.title || 'Untitled'}</div>
      <div className="flex items-center gap-2 mt-1">
        <span className="text-zara-accent">{(source.score * 100).toFixed(0)}%</span>
        <span className="text-zara-muted">{source.source}</span>
      </div>
    </div>
  )
}
