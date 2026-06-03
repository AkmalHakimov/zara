import React, { useCallback, useEffect, useState } from 'react'
import ReactFlow, {
  Background,
  Controls,
  MiniMap,
  useNodesState,
  useEdgesState,
  type Node,
  type Edge,
} from 'reactflow'
import 'reactflow/dist/style.css'
import ReactMarkdown from 'react-markdown'
import { X } from 'lucide-react'
import { api, type NoteDetail } from '../api'

export default function Graph() {
  const [nodes, setNodes, onNodesChange] = useNodesState([])
  const [edges, setEdges, onEdgesChange] = useEdgesState([])
  const [selected, setSelected] = useState<NoteDetail | null>(null)
  const [loading, setLoading] = useState(true)
  const [filter, setFilter] = useState('')

  useEffect(() => {
    api.graph().then(data => {
      const rfNodes: Node[] = data.nodes.map(n => ({
        id: n.id,
        data: {
          label: n.data.label,
          color: n.data.color,
          path_id: n.data.path_id,
          type: n.data.type,
        },
        position: n.position,
        style: {
          background: n.data.color + '22',
          border: `1.5px solid ${n.data.color}`,
          color: '#e2e8f0',
          borderRadius: 8,
          fontSize: 11,
          padding: '4px 8px',
        },
      }))
      const rfEdges: Edge[] = data.edges.map(e => ({
        id: e.id,
        source: e.source,
        target: e.target,
        style: { stroke: '#2a2d3e', strokeWidth: 1.5 },
        animated: false,
      }))
      setNodes(rfNodes)
      setEdges(rfEdges)
      setLoading(false)
    }).catch(() => setLoading(false))
  }, [])

  const onNodeClick = useCallback((_: React.MouseEvent, node: Node) => {
    const pathId = node.data.path_id as string
    if (!pathId) return
    api.note(pathId).then(setSelected).catch(console.error)
  }, [])

  const filteredNodes = filter
    ? nodes.map(n => ({
        ...n,
        style: {
          ...n.style,
          opacity: (n.data.label as string).toLowerCase().includes(filter.toLowerCase()) ? 1 : 0.2,
        },
      }))
    : nodes

  return (
    <div className="flex h-full relative">
      {/* Search bar overlay */}
      <div className="absolute top-4 left-4 z-10">
        <input
          value={filter}
          onChange={e => setFilter(e.target.value)}
          placeholder="Filter nodes…"
          className="bg-zara-surface border border-zara-border rounded-lg px-3 py-2 text-sm
            text-slate-200 placeholder-zara-muted focus:outline-none focus:border-zara-accent w-48"
        />
      </div>

      {loading && (
        <div className="absolute inset-0 flex items-center justify-center z-20 bg-zara-bg/80">
          <span className="text-zara-muted text-sm animate-pulse">Loading graph…</span>
        </div>
      )}

      <ReactFlow
        nodes={filteredNodes}
        edges={edges}
        onNodesChange={onNodesChange}
        onEdgesChange={onEdgesChange}
        onNodeClick={onNodeClick}
        fitView
        attributionPosition="bottom-right"
      >
        <Background color="#2a2d3e" gap={20} />
        <Controls />
        <MiniMap
          nodeColor={n => (n.style?.border as string)?.replace('1.5px solid ', '') ?? '#6b7280'}
          style={{ background: '#1a1d27' }}
        />
      </ReactFlow>

      {/* Node detail panel */}
      {selected && (
        <div className="absolute right-0 top-0 h-full w-80 bg-zara-surface border-l border-zara-border
          overflow-y-auto z-20 p-4 space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="font-semibold text-sm truncate">{selected.title}</h2>
            <button onClick={() => setSelected(null)} className="text-zara-muted hover:text-white">
              <X size={16} />
            </button>
          </div>
          {selected.tags.length > 0 && (
            <div className="flex flex-wrap gap-1">
              {selected.tags.map(t => (
                <span key={t} className="text-xs bg-zara-border text-zara-muted rounded px-1.5 py-0.5">#{t}</span>
              ))}
            </div>
          )}
          <div className="text-sm prose prose-invert prose-sm max-w-none">
            <ReactMarkdown>{selected.content || '*(empty)*'}</ReactMarkdown>
          </div>
          {selected.links.length > 0 && (
            <div>
              <p className="text-xs font-medium text-zara-muted mb-1">Links</p>
              <div className="flex flex-wrap gap-1">
                {selected.links.map(l => (
                  <span key={l} className="text-xs bg-indigo-900/40 text-indigo-300 rounded px-1.5 py-0.5">[[{l}]]</span>
                ))}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  )
}
