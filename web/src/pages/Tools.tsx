import React, { useEffect, useState } from 'react'
import { Toggle } from 'lucide-react'
import { api, type Tool } from '../api'

export default function Tools() {
  const [tools, setTools] = useState<Tool[]>([])
  const [audit, setAudit] = useState('')
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    Promise.all([api.tools(), api.audit(100)]).then(([t, a]) => {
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
    read: 'text-green-400',
    write: 'text-orange-400',
  }

  return (
    <div className="h-full flex flex-col">
      <div className="border-b border-zara-border px-6 py-4">
        <h1 className="font-semibold text-lg">Tools</h1>
        <p className="text-xs text-zara-muted">Manage Zara's tool permissions</p>
      </div>

      <div className="flex-1 overflow-y-auto p-6 space-y-6">
        {/* Tool cards */}
        {loading ? (
          <p className="text-sm text-zara-muted animate-pulse">Loading…</p>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {tools.map(tool => (
              <div
                key={tool.name}
                className="bg-zara-surface border border-zara-border rounded-xl p-4 flex items-start gap-4"
              >
                <div className="flex-1 min-w-0">
                  <div className="flex items-center gap-2 mb-1">
                    <span className="font-medium text-sm">{tool.name}</span>
                    <span className={`text-xs ${ACCESS_COLORS[tool.access_level] ?? 'text-zara-muted'}`}>
                      {tool.access_level}
                    </span>
                  </div>
                  <p className="text-xs text-zara-muted">{tool.description}</p>
                </div>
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
            ))}
          </div>
        )}

        {/* Audit log */}
        <div>
          <h2 className="text-sm font-semibold mb-3 text-zara-muted">Audit Log</h2>
          <pre className="text-xs bg-zara-surface border border-zara-border rounded-xl p-4
            overflow-x-auto text-slate-300 whitespace-pre-wrap max-h-80 overflow-y-auto">
            {audit || '(empty)'}
          </pre>
        </div>
      </div>
    </div>
  )
}
