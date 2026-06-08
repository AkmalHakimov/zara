import React, { useEffect, useState } from 'react'
import { CheckCircle, XCircle, Clock } from 'lucide-react'
import { api, type Tool } from '../api'

export default function Tools() {
  const [tools, setTools] = useState<Tool[]>([])
  const [audit, setAudit] = useState('')
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    Promise.all([api.tools(), api.audit(150)]).then(([t, a]) => {
      setTools(t)
      setAudit(a.log)
      setLoading(false)
    })
  }, [])

  const toggle = async (tool: Tool) => {
    if (tool.enabled) {
      await api.disableTool(tool.name)
    } else {
      await api.enableTool(tool.name)
    }
    setTools(prev => prev.map(t => t.name === tool.name ? { ...t, enabled: !t.enabled } : t))
  }

  const ACCESS_COLORS: Record<string, string> = {
    read:  'text-green-400 bg-green-400/10 border-green-400/20',
    write: 'text-orange-400 bg-orange-400/10 border-orange-400/20',
  }

  const TOOL_ICONS: Record<string, string> = {
    weather:        '🌤',
    calendar_read:  '📅',
    calendar_create:'📅',
    web_search:     '🔍',
    github:         '🐙',
    gmail_search:   '📧',
    gmail_draft:    '📧',
    contacts:       '👥',
    drive:          '📁',
    maps:           '🗺',
  }

  return (
    <div className="h-full flex flex-col">
      <div className="border-b border-zara-border px-6 py-4">
        <h1 className="font-semibold text-lg">Tools</h1>
        <p className="text-xs text-zara-muted">manage zara's external integrations</p>
      </div>

      <div className="flex-1 overflow-y-auto p-6 space-y-6">
        {/* Tool cards */}
        {loading ? (
          <p className="text-sm text-zara-muted animate-pulse">loading…</p>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {tools.map(tool => (
              <div
                key={tool.name}
                className={`bg-zara-surface border rounded-xl p-4 transition-colors
                  ${tool.enabled ? 'border-zara-border' : 'border-zara-border/50 opacity-60'}`}
              >
                {/* Header */}
                <div className="flex items-start justify-between gap-3 mb-2">
                  <div className="flex items-center gap-2 min-w-0">
                    <span className="text-lg">{TOOL_ICONS[tool.name] ?? '🔧'}</span>
                    <div className="min-w-0">
                      <span className="font-medium text-sm">{tool.name}</span>
                      <span className={`ml-2 text-xs px-1.5 py-0.5 rounded border
                        ${ACCESS_COLORS[tool.access_level] ?? 'text-zara-muted'}`}>
                        {tool.access_level}
                      </span>
                    </div>
                  </div>
                  {/* Toggle */}
                  <button
                    onClick={() => toggle(tool)}
                    className={`relative w-10 h-6 rounded-full transition-colors flex-shrink-0
                      ${tool.enabled ? 'bg-zara-accent' : 'bg-zara-border'}`}
                  >
                    <span
                      className={`absolute top-0.5 left-0.5 w-5 h-5 rounded-full bg-white shadow transition-transform
                        ${tool.enabled ? 'translate-x-4' : 'translate-x-0'}`}
                    />
                  </button>
                </div>

                {/* Description */}
                <p className="text-xs text-zara-muted mb-2">{tool.description}</p>

                {/* Status row */}
                <div className="flex items-center gap-3 text-xs">
                  {/* Configured indicator */}
                  {tool.configured ? (
                    <span className="flex items-center gap-1 text-green-400">
                      <CheckCircle size={11} /> connected
                    </span>
                  ) : (
                    <span className="flex items-center gap-1 text-zara-muted">
                      <XCircle size={11} /> not set up
                    </span>
                  )}
                  {/* Last used */}
                  {tool.last_used_ago && (
                    <span className="flex items-center gap-1 text-zara-muted">
                      <Clock size={11} /> {tool.last_used_ago}
                    </span>
                  )}
                </div>

                {/* Setup hint (only when not configured) */}
                {!tool.configured && tool.setup_hint && (
                  <p className="mt-2 text-xs text-amber-400/80 border border-amber-400/20
                    bg-amber-400/5 rounded-lg px-3 py-2">
                    {tool.setup_hint}
                  </p>
                )}
              </div>
            ))}
          </div>
        )}

        {/* Audit log */}
        <div>
          <h2 className="text-sm font-semibold mb-3 text-zara-muted uppercase tracking-wide">Audit Log</h2>
          <pre className="text-xs bg-zara-surface border border-zara-border rounded-xl p-4
            overflow-x-auto text-slate-300 whitespace-pre-wrap max-h-80 overflow-y-auto font-mono">
            {audit || '(empty — no tool actions yet)'}
          </pre>
        </div>
      </div>
    </div>
  )
}
