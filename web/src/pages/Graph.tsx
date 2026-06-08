import { useEffect, useRef, useState, useCallback } from 'react'
import ForceGraph2D from 'react-force-graph-2d'
import ReactMarkdown from 'react-markdown'
import { X, Search } from 'lucide-react'
import { api, isMiniApp, type NoteDetail, type MiniGraphNode } from '../api'
import { t } from '../i18n'

// ── Type colors matching Obsidian palette ──────────────────────────────────
const TYPE_COLOR: Record<string, string> = {
  person:     '#e05252',  // red
  project:    '#e8a838',  // orange
  task:       '#5b9bd5',  // blue
  event:      '#9b59b6',  // purple
  preference: '#2ecc71',  // green
  fact:       '#95a5a6',  // gray
  email:      '#3498db',  // light blue
  decision:   '#f39c12',  // amber
  goal:       '#1abc9c',  // teal
  style:      '#e74c3c',  // red
  note:       '#7f8c8d',  // muted gray
  daily:      '#27ae60',  // dark green
  entity:     '#8e44ad',  // violet
}

function nodeColor(node: any): string {
  return TYPE_COLOR[node.type] ?? '#94a3b8'
}

function nodeSize(node: any): number {
  // Larger nodes for more connections
  const deg = (node.neighbors?.length ?? 0)
  return Math.max(3, Math.min(14, 3 + deg * 1.2))
}

// Mini App selected node detail (Agent 1 graph shape — no path_id, uses summary)
interface MiniNodeDetail {
  id: string
  label: string
  type: string
  summary?: string
  confidence?: number
  updated_at?: string
}

export default function Graph() {
  const fgRef = useRef<any>(null)
  const [graphData, setGraphData] = useState<{ nodes: any[]; links: any[] }>({ nodes: [], links: [] })
  const [selected, setSelected]       = useState<NoteDetail | null>(null)
  const [selectedMini, setSelectedMini] = useState<MiniNodeDetail | null>(null)
  const [hoveredNode, setHoveredNode] = useState<any>(null)
  const [filter, setFilter]           = useState('')
  const [loading, setLoading]         = useState(true)
  const [loadError, setLoadError]     = useState(false)
  const [highlightNodes, setHighlightNodes] = useState<Set<string>>(new Set())
  const [highlightLinks, setHighlightLinks] = useState<Set<string>>(new Set())

  const miniApp = isMiniApp()

  const loadGraph = useCallback(() => {
    setLoading(true)
    setLoadError(false)

    if (miniApp) {
      api.miniGraph({ limit: 300 }).then(data => {
        const nodeMap: Record<string, any> = {}
        const nodes = data.nodes.map((n: MiniGraphNode) => ({
          id:        n.id,
          label:     n.label,
          type:      n.type ?? 'fact',
          summary:   n.summary,
          confidence: n.confidence,
          updated_at: n.updated_at,
          neighbors: [] as string[],
        }))
        nodes.forEach(n => { nodeMap[n.id] = n })

        const links = data.edges.map((e: any) => {
          nodeMap[e.source]?.neighbors.push(e.target)
          nodeMap[e.target]?.neighbors.push(e.source)
          return { id: e.id, source: e.source, target: e.target }
        })

        setGraphData({ nodes, links })
        setLoading(false)
        setTimeout(() => fgRef.current?.d3Force('charge')?.strength(-80), 100)
      }).catch(() => {
        setLoading(false)
        setLoadError(true)
      })
    } else {
      api.graph().then(data => {
        const nodeMap: Record<string, any> = {}
        const nodes = data.nodes.map((n: any) => ({
          id:        n.id,
          label:     n.data.label,
          type:      n.data.type ?? 'note',
          path_id:   n.data.path_id,
          tags:      n.data.tags ?? [],
          neighbors: [] as string[],
        }))
        nodes.forEach(n => { nodeMap[n.id] = n })

        const links = data.edges.map((e: any) => {
          nodeMap[e.source]?.neighbors.push(e.target)
          nodeMap[e.target]?.neighbors.push(e.source)
          return { id: e.id, source: e.source, target: e.target }
        })

        setGraphData({ nodes, links })
        setLoading(false)
        setTimeout(() => fgRef.current?.d3Force('charge')?.strength(-60), 100)
      }).catch(() => {
        setLoading(false)
        setLoadError(true)
      })
    }
  }, [miniApp])

  useEffect(() => { loadGraph() }, [loadGraph])

  const handleNodeClick = useCallback((node: any) => {
    // Highlight node + neighbors
    const neighbors = new Set<string>([node.id, ...(node.neighbors ?? [])])
    const links     = new Set<string>(
      graphData.links
        .filter(l => l.source?.id === node.id || l.target?.id === node.id
                  || l.source === node.id || l.target === node.id)
        .map(l => l.id)
    )
    setHighlightNodes(neighbors)
    setHighlightLinks(links)

    if (miniApp) {
      // Mini App: show inline node details (no vault note fetch)
      setSelectedMini({ id: node.id, label: node.label, type: node.type,
        summary: node.summary, confidence: node.confidence, updated_at: node.updated_at })
      setSelected(null)
    } else {
      if (!node.path_id) return
      api.note(node.path_id).then(setSelected).catch(console.error)
      setSelectedMini(null)
    }
  }, [graphData.links, miniApp])

  const handleBackgroundClick = useCallback(() => {
    setHighlightNodes(new Set())
    setHighlightLinks(new Set())
  }, [])

  const paintNode = useCallback((node: any, ctx: CanvasRenderingContext2D, globalScale: number) => {
    const r      = nodeSize(node)
    const active = highlightNodes.size === 0 || highlightNodes.has(node.id)
    const color  = nodeColor(node)
    const alpha  = active ? 1 : 0.15

    // Glow for highlighted/hovered
    if (active && highlightNodes.has(node.id) && highlightNodes.size > 0) {
      ctx.shadowBlur  = 12
      ctx.shadowColor = color
    } else {
      ctx.shadowBlur = 0
    }

    ctx.beginPath()
    ctx.arc(node.x!, node.y!, r, 0, 2 * Math.PI)
    ctx.fillStyle = color + Math.round(alpha * 255).toString(16).padStart(2, '0')
    ctx.fill()
    ctx.shadowBlur = 0

    // Label — only show when zoomed in enough or highlighted
    const showLabel = globalScale > 1.2 || (highlightNodes.size > 0 && highlightNodes.has(node.id))
    const matchesFilter = filter && node.label.toLowerCase().includes(filter.toLowerCase())

    if (showLabel || matchesFilter || node.id === hoveredNode?.id) {
      const fontSize = Math.max(8, 10 / globalScale)
      ctx.font        = `${fontSize}px Inter, sans-serif`
      ctx.fillStyle   = active ? '#e2e8f0' : '#e2e8f033'
      ctx.textAlign   = 'center'
      ctx.fillText(node.label, node.x!, node.y! + r + fontSize * 1.1)
    }
  }, [highlightNodes, hoveredNode, filter])

  const paintLink = useCallback((link: any, ctx: CanvasRenderingContext2D) => {
    const active = highlightLinks.size === 0 || highlightLinks.has(link.id)
    ctx.strokeStyle = active ? '#4a5568cc' : '#4a556833'
    ctx.lineWidth   = active && highlightLinks.has(link.id) ? 1.5 : 0.8
    const src = link.source, tgt = link.target
    const sx  = src.x ?? src, sy = src.y ?? src
    const tx  = tgt.x ?? tgt, ty = tgt.y ?? tgt
    ctx.beginPath()
    ctx.moveTo(sx, sy)
    ctx.lineTo(tx, ty)
    ctx.stroke()
  }, [highlightLinks])

  // Filter: dim non-matching nodes
  const filteredData = filter ? {
    ...graphData,
    nodes: graphData.nodes.map(n => ({
      ...n,
      _dimmed: !n.label.toLowerCase().includes(filter.toLowerCase()),
    }))
  } : graphData

  return (
    <div className="relative w-full h-full bg-[#0f1117]">

      {/* Search */}
      <div className="absolute top-4 left-4 z-10 flex items-center gap-2">
        <div className="flex items-center gap-2 bg-[#1a1d27]/90 border border-[#2a2d3e] rounded-lg px-3 py-2">
          <Search size={14} className="text-slate-500" />
          <input
            value={filter}
            onChange={e => setFilter(e.target.value)}
            placeholder={t('searchPlaceholder')}
            className="bg-transparent text-sm text-slate-200 placeholder-slate-600 focus:outline-none w-40"
          />
        </div>
        <span className="text-xs text-slate-600">
          {graphData.nodes.length} nodes · {graphData.links.length} edges
        </span>
      </div>

      {/* Legend */}
      <div className="absolute top-4 right-4 z-10 bg-[#1a1d27]/90 border border-[#2a2d3e] rounded-lg p-3 space-y-1">
        {Object.entries(TYPE_COLOR).slice(0, 8).map(([type, color]) => (
          <div key={type} className="flex items-center gap-2">
            <div className="w-2.5 h-2.5 rounded-full" style={{ background: color }} />
            <span className="text-xs text-slate-400">{type}</span>
          </div>
        ))}
      </div>

      {loading && (
        <div className="absolute inset-0 flex items-center justify-center z-20">
          <span className="text-slate-500 text-sm animate-pulse">{t('loading')}</span>
        </div>
      )}

      {loadError && !loading && (
        <div
          className="absolute inset-0 flex items-center justify-center z-20 cursor-pointer"
          onClick={loadGraph}
        >
          <span className="text-rose-400 text-sm">{t('loadError')}</span>
        </div>
      )}

      <ForceGraph2D
        ref={fgRef}
        graphData={filteredData}
        backgroundColor="#0f1117"
        nodeCanvasObject={paintNode}
        nodeCanvasObjectMode={() => 'replace'}
        linkCanvasObject={paintLink}
        linkCanvasObjectMode={() => 'replace'}
        onNodeClick={handleNodeClick}
        onNodeHover={node => setHoveredNode(node)}
        onBackgroundClick={handleBackgroundClick}
        nodeRelSize={4}
        linkDirectionalParticles={0}
        d3AlphaDecay={0.015}
        d3VelocityDecay={0.3}
        cooldownTicks={200}
        enableNodeDrag={true}
        enableZoomInteraction={true}
      />

      {/* Legacy vault node detail panel */}
      {selected && !miniApp && (
        <div className="absolute right-0 top-0 h-full w-80 bg-[#1a1d27]/95 border-l border-[#2a2d3e]
          overflow-y-auto z-20 p-4 space-y-3 backdrop-blur-sm">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <div
                className="w-3 h-3 rounded-full flex-shrink-0"
                style={{ background: TYPE_COLOR[(selected.frontmatter?.type as string) ?? 'note'] ?? '#94a3b8' }}
              />
              <h2 className="font-semibold text-sm text-slate-200 truncate">{selected.title}</h2>
            </div>
            <button
              onClick={() => { setSelected(null); setHighlightNodes(new Set()); setHighlightLinks(new Set()) }}
              className="text-slate-600 hover:text-slate-300 ml-2 flex-shrink-0"
            >
              <X size={16} />
            </button>
          </div>

          {selected.tags?.length > 0 && (
            <div className="flex flex-wrap gap-1">
              {selected.tags.map((tag: string) => (
                <span key={tag} className="text-xs bg-[#2a2d3e] text-slate-400 rounded px-1.5 py-0.5">#{tag}</span>
              ))}
            </div>
          )}

          <div className="text-xs text-slate-300 prose prose-invert prose-sm max-w-none leading-relaxed">
            <ReactMarkdown>{selected.content || '*(empty)*'}</ReactMarkdown>
          </div>

          {selected.links?.length > 0 && (
            <div>
              <p className="text-xs font-medium text-slate-500 mb-1">Links</p>
              <div className="flex flex-wrap gap-1">
                {selected.links.map((l: string) => (
                  <span key={l} className="text-xs bg-indigo-900/40 text-indigo-300 rounded px-1.5 py-0.5 cursor-pointer
                    hover:bg-indigo-800/60"
                    onClick={() => {
                      const node = graphData.nodes.find(n => n.id === l || n.label === l)
                      if (node) handleNodeClick(node)
                    }}
                  >[[{l}]]</span>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      {/* Mini App node detail panel */}
      {selectedMini && miniApp && (
        <div className="absolute right-0 top-0 h-full w-72 bg-[#1a1d27]/95 border-l border-[#2a2d3e]
          overflow-y-auto z-20 p-4 space-y-3 backdrop-blur-sm">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <div
                className="w-3 h-3 rounded-full flex-shrink-0"
                style={{ background: TYPE_COLOR[selectedMini.type] ?? '#94a3b8' }}
              />
              <h2 className="font-semibold text-sm text-slate-200 truncate">{selectedMini.label}</h2>
            </div>
            <button
              onClick={() => { setSelectedMini(null); setHighlightNodes(new Set()); setHighlightLinks(new Set()) }}
              className="text-slate-600 hover:text-slate-300 ml-2 flex-shrink-0"
              aria-label={t('close')}
            >
              <X size={16} />
            </button>
          </div>

          <div className="space-y-1">
            <div className="flex gap-2">
              <span className="text-xs text-slate-500 w-20 shrink-0">{t('type')}</span>
              <span className="text-xs text-slate-300">{selectedMini.type}</span>
            </div>
            {selectedMini.confidence !== undefined && (
              <div className="flex gap-2">
                <span className="text-xs text-slate-500 w-20 shrink-0">{t('confidence')}</span>
                <span className="text-xs text-slate-300">{Math.round(selectedMini.confidence * 100)}%</span>
              </div>
            )}
            {selectedMini.updated_at && (
              <div className="flex gap-2">
                <span className="text-xs text-slate-500 w-20 shrink-0">{t('updated')}</span>
                <span className="text-xs text-slate-400">{new Date(selectedMini.updated_at).toLocaleDateString()}</span>
              </div>
            )}
          </div>

          {selectedMini.summary && (
            <div className="text-xs text-slate-300 leading-relaxed">
              {selectedMini.summary}
            </div>
          )}
        </div>
      )}
    </div>
  )
}
