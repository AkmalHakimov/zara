import React, { useEffect, useState } from 'react'
import { api, type Memory } from '../api'
import MemoryCard from '../components/MemoryCard'

const TABS = ['pending', 'approved', 'all'] as const
type Tab = typeof TABS[number]

export default function Memories() {
  const [tab, setTab] = useState<Tab>('pending')
  const [memories, setMemories] = useState<Memory[]>([])
  const [loading, setLoading] = useState(true)

  const load = async (t: Tab) => {
    setLoading(true)
    try {
      const data = await api.memories(t === 'all' ? undefined : t)
      setMemories(data)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => { load(tab) }, [tab])

  const handleApprove = async (id: string) => {
    await api.approveMemory(id)
    setMemories(prev => prev.map(m => m.id === id ? { ...m, status: 'approved' } : m))
  }

  const handleReject = async (id: string) => {
    await api.rejectMemory(id)
    setMemories(prev => prev.map(m => m.id === id ? { ...m, status: 'rejected' } : m))
  }

  const handleDelete = async (id: string) => {
    await api.deleteMemory(id)
    setMemories(prev => prev.filter(m => m.id !== id))
  }

  const bulkApprove = async () => {
    const pending = memories.filter(m => m.status === 'pending')
    await Promise.all(pending.map(m => api.approveMemory(m.id)))
    setMemories(prev => prev.map(m => m.status === 'pending' ? { ...m, status: 'approved' } : m))
  }

  const pendingCount = memories.filter(m => m.status === 'pending').length

  return (
    <div className="h-full flex flex-col">
      {/* Header */}
      <div className="border-b border-zara-border px-6 py-4 flex items-center justify-between">
        <div>
          <h1 className="font-semibold text-lg">Memories</h1>
          <p className="text-xs text-zara-muted">Review and manage extracted memories</p>
        </div>
        {tab === 'pending' && pendingCount > 0 && (
          <button
            onClick={bulkApprove}
            className="text-xs px-3 py-1.5 rounded-lg bg-green-700 hover:bg-green-600 text-white transition-colors"
          >
            Approve all ({pendingCount})
          </button>
        )}
      </div>

      {/* Tabs */}
      <div className="flex gap-1 px-6 pt-4">
        {TABS.map(t => (
          <button
            key={t}
            onClick={() => setTab(t)}
            className={`px-4 py-1.5 rounded-lg text-sm capitalize transition-colors
              ${tab === t
                ? 'bg-zara-accent text-white'
                : 'text-zara-muted hover:text-slate-200 hover:bg-zara-border'}`}
          >
            {t}
          </button>
        ))}
      </div>

      {/* Grid */}
      <div className="flex-1 overflow-y-auto p-6">
        {loading ? (
          <p className="text-sm text-zara-muted animate-pulse">Loading…</p>
        ) : memories.length === 0 ? (
          <p className="text-sm text-zara-muted">No memories in this tab.</p>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
            {memories.map(m => (
              <MemoryCard
                key={m.id}
                memory={m}
                onApprove={m.status === 'pending' ? () => handleApprove(m.id) : undefined}
                onReject={m.status === 'pending' ? () => handleReject(m.id) : undefined}
                onDelete={() => handleDelete(m.id)}
              />
            ))}
          </div>
        )}
      </div>
    </div>
  )
}
