import { useEffect, useRef, useState, useCallback } from 'react'
import ForceGraph2D from 'react-force-graph-2d'
import { X } from 'lucide-react'
import { api, isMiniApp, type NoteDetail, type MiniGraphNode } from '../api'

const TYPE_COLOR: Record<string, string> = {
  person:     '#e05252',
  project:    '#e8a838',
  task:       '#5b9bd5',
  event:      '#9b59b6',
  preference: '#2ecc71',
  fact:       '#95a5a6',
  email:      '#3498db',
  decision:   '#f39c12',
  goal:       '#1abc9c',
  style:      '#e74c3c',
  note:       '#7f8c8d',
  daily:      '#27ae60',
  entity:     '#8e44ad',
}

function nodeColor(node: any): string {
  return TYPE_COLOR[node.type] ?? '#94a3b8'
}

function nodeSize(node: any): number {
  const deg = node.neighbors?.length ?? 0
  return Math.max(4, Math.min(16, 4 + deg * 1.5))
}

interface MiniNodeDetail {
  id: string; label: string; type: string
  summary?: string; confidence?: number; updated_at?: string
}

export default function Graph() {
  const fgRef = useRef<any>(null)
  const [graphData, setGraphData] = useState<{ nodes: any[]; links: any[] }>({ nodes: [], links: [] })
  const [selected, setSelected]     = useState<NoteDetail | null>(null)
  const [selectedMini, setSelectedMini] = useState<MiniNodeDetail | null>(null)
  const [loading, setLoading]       = useState(true)
  const [loadError, setLoadError]   = useState(false)
  const [showLegend, setShowLegend] = useState(false)
  const [highlightNodes, setHighlightNodes] = useState<Set<string>>(new Set())
  const [highlightLinks, setHighlightLinks] = useState<Set<string>>(new Set())

  const miniApp = isMiniApp()
  const W = window.innerWidth
  const H = window.innerHeight

  const applyForces = useCallback(() => {
    const fg = fgRef.current
    if (!fg) return
    fg.d3Force('charge')?.strength(-220)
    fg.d3Force('link')?.distance(70)
    fg.d3Force('center')?.strength(0.05)
  }, [])

  const loadGraph = useCallback(() => {
    setLoading(true)
    setLoadError(false)

    const promise = miniApp ? api.miniGraph({ limit: 300 }) : api.graph()

    promise.then((data: any) => {
      const nodeMap: Record<string, any> = {}

      const nodes = miniApp
        ? data.nodes.map((n: MiniGraphNode) => ({
            id: n.id, label: n.label, type: n.type ?? 'fact',
            summary: n.summary, confidence: n.confidence,
            updated_at: n.updated_at, neighbors: [] as string[],
          }))
        : data.nodes.map((n: any) => ({
            id: n.id, label: n.data.label, type: n.data.type ?? 'note',
            path_id: n.data.path_id, tags: n.data.tags ?? [],
            neighbors: [] as string[],
          }))

      nodes.forEach((n: any) => { nodeMap[n.id] = n })

      const links = (miniApp ? data.edges : data.edges).map((e: any) => {
        nodeMap[e.source]?.neighbors.push(e.target)
        nodeMap[e.target]?.neighbors.push(e.source)
        return { id: e.id, source: e.source, target: e.target }
      })

      setGraphData({ nodes, links })
      setLoading(false)
      setTimeout(applyForces, 100)
    }).catch(() => {
      setLoading(false)
      setLoadError(true)
    })
  }, [miniApp, applyForces])

  useEffect(() => { loadGraph() }, [loadGraph])

  const handleNodeClick = useCallback((node: any) => {
    const neighbors = new Set<string>([node.id, ...(node.neighbors ?? [])])
    const links = new Set<string>(
      graphData.links
        .filter(l => l.source?.id === node.id || l.target?.id === node.id
                  || l.source === node.id || l.target === node.id)
        .map(l => l.id)
    )
    setHighlightNodes(neighbors)
    setHighlightLinks(links)

    if (miniApp) {
      setSelectedMini({ id: node.id, label: node.label, type: node.type,
        summary: node.summary, confidence: node.confidence, updated_at: node.updated_at })
      setSelected(null)
    } else {
      if (!node.path_id) return
      api.note(node.path_id).then(note => {
        setSelected(note)
        setSelectedMini(null)
      }).catch(() => {})
    }
  }, [graphData.links, miniApp])

  const handleBackgroundClick = useCallback(() => {
    setHighlightNodes(new Set())
    setHighlightLinks(new Set())
    setSelected(null)
    setSelectedMini(null)
  }, [])

  const paintNode = useCallback((node: any, ctx: CanvasRenderingContext2D, globalScale: number) => {
    const r = nodeSize(node)
    const active = highlightNodes.size === 0 || highlightNodes.has(node.id)
    const color  = nodeColor(node)
    const alpha  = active ? 1 : 0.12

    if (active && highlightNodes.has(node.id) && highlightNodes.size > 0) {
      ctx.shadowBlur = 14; ctx.shadowColor = color
    } else {
      ctx.shadowBlur = 0
    }
    ctx.beginPath()
    ctx.arc(node.x!, node.y!, r, 0, 2 * Math.PI)
    ctx.fillStyle = color + Math.round(alpha * 255).toString(16).padStart(2, '0')
    ctx.fill()
    ctx.shadowBlur = 0

    const showLabel = globalScale > 1.4 || (highlightNodes.size > 0 && highlightNodes.has(node.id))
    if (showLabel) {
      const fontSize = Math.max(9, 11 / globalScale)
      ctx.font = `${fontSize}px Inter, sans-serif`
      ctx.fillStyle = active ? '#e2e8f0' : '#e2e8f033'
      ctx.textAlign = 'center'
      const maxLen = 24
      const label = node.label.length > maxLen ? node.label.slice(0, maxLen) + '…' : node.label
      ctx.fillText(label, node.x!, node.y! + r + fontSize * 1.2)
    }
  }, [highlightNodes])

  const paintLink = useCallback((link: any, ctx: CanvasRenderingContext2D) => {
    const active = highlightLinks.size === 0 || highlightLinks.has(link.id)
    ctx.strokeStyle = active ? '#4a5568cc' : '#4a556822'
    ctx.lineWidth   = active && highlightLinks.has(link.id) ? 1.5 : 0.6
    const sx = (link.source?.x ?? link.source), sy = (link.source?.y ?? link.source)
    const tx = (link.target?.x ?? link.target), ty = (link.target?.y ?? link.target)
    ctx.beginPath(); ctx.moveTo(sx, sy); ctx.lineTo(tx, ty); ctx.stroke()
  }, [highlightLinks])

  const closePanel = useCallback(() => {
    setSelected(null); setSelectedMini(null)
    setHighlightNodes(new Set()); setHighlightLinks(new Set())
  }, [])

  // unique types present in current graph
  const presentTypes = [...new Set(graphData.nodes.map(n => n.type))].filter(Boolean)

  return (
    <div className="relative bg-[#0d0f18]" style={{ width: W, height: H, overflow: 'hidden' }}>

      {/* Top bar */}
      <div className="absolute top-0 left-0 right-0 z-10 flex items-center justify-between px-3 pt-3 pb-2 pointer-events-none">
        <span className="text-[11px] text-slate-500 pointer-events-none">
          {graphData.nodes.length} memories
        </span>
        <button
          className="pointer-events-auto text-[11px] text-slate-500 bg-[#1a1d27]/80 border border-[#2a2d3e] rounded-full px-3 py-1"
          onClick={() => setShowLegend(v => !v)}
        >
          {showLegend ? 'hide' : 'legend'}
        </button>
      </div>

      {/* Legend — compact, togglable */}
      {showLegend && (
        <div className="absolute top-10 right-3 z-20 bg-[#1a1d27]/95 border border-[#2a2d3e] rounded-xl p-3 grid grid-cols-2 gap-x-4 gap-y-1.5">
          {presentTypes.map(type => (
            <div key={type} className="flex items-center gap-1.5">
              <div className="w-2 h-2 rounded-full flex-shrink-0" style={{ background: TYPE_COLOR[type] ?? '#94a3b8' }} />
              <span className="text-[10px] text-slate-400">{type}</span>
            </div>
          ))}
        </div>
      )}

      {/* Loading */}
      {loading && (
        <div className="absolute inset-0 flex items-center justify-center z-20">
          <span className="text-slate-500 text-sm animate-pulse">loading memories…</span>
        </div>
      )}

      {/* Error */}
      {loadError && !loading && (
        <div className="absolute inset-0 flex items-center justify-center z-20" onClick={loadGraph}>
          <span className="text-rose-400 text-sm">failed to load — tap to retry</span>
        </div>
      )}

      {/* Graph canvas */}
      <ForceGraph2D
        ref={fgRef}
        graphData={graphData}
        width={W}
        height={H}
        backgroundColor="#0d0f18"
        nodeCanvasObject={paintNode}
        nodeCanvasObjectMode={() => 'replace'}
        linkCanvasObject={paintLink}
        linkCanvasObjectMode={() => 'replace'}
        onNodeClick={handleNodeClick}
        onBackgroundClick={handleBackgroundClick}
        nodeRelSize={5}
        d3AlphaDecay={0.008}
        d3VelocityDecay={0.25}
        cooldownTicks={400}
        enableNodeDrag={true}
        enableZoomInteraction={true}
        minZoom={0.3}
        maxZoom={8}
      />

      {/* Node detail — bottom sheet on mobile */}
      {(selected || selectedMini) && (
        <div className="absolute bottom-0 left-0 right-0 z-30 bg-[#1a1d27]/97 border-t border-[#2a2d3e] rounded-t-2xl p-4 space-y-3 backdrop-blur-sm max-h-[50vh] overflow-y-auto">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <div className="w-3 h-3 rounded-full flex-shrink-0"
                style={{ background: TYPE_COLOR[(selectedMini?.type ?? (selected?.frontmatter?.type as string)) ?? 'note'] ?? '#94a3b8' }} />
              <h2 className="font-semibold text-sm text-slate-200 leading-tight">
                {selectedMini?.label ?? selected?.title}
              </h2>
            </div>
            <button onClick={closePanel} className="text-slate-500 hover:text-slate-300 ml-2 flex-shrink-0">
              <X size={16} />
            </button>
          </div>

          {selectedMini && (
            <div className="space-y-1.5">
              <div className="flex gap-2">
                <span className="text-[11px] text-slate-500 w-20 shrink-0">type</span>
                <span className="text-[11px] text-slate-300">{selectedMini.type}</span>
              </div>
              {selectedMini.confidence !== undefined && (
                <div className="flex gap-2">
                  <span className="text-[11px] text-slate-500 w-20 shrink-0">confidence</span>
                  <span className="text-[11px] text-slate-300">{Math.round(selectedMini.confidence * 100)}%</span>
                </div>
              )}
              {selectedMini.summary && (
                <p className="text-xs text-slate-300 leading-relaxed pt-1">{selectedMini.summary}</p>
              )}
            </div>
          )}

          {selected && (
            <>
              {selected.tags?.length > 0 && (
                <div className="flex flex-wrap gap-1">
                  {selected.tags.map((tag: string) => (
                    <span key={tag} className="text-[10px] bg-[#2a2d3e] text-slate-400 rounded px-1.5 py-0.5">#{tag}</span>
                  ))}
                </div>
              )}
              <p className="text-xs text-slate-300 leading-relaxed">{selected.content?.slice(0, 300) || '(empty)'}</p>
            </>
          )}
        </div>
      )}
    </div>
  )
}
