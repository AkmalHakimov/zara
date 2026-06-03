import React, { useState, useRef, useEffect } from 'react'
import { Send, ChevronRight, ChevronLeft } from 'lucide-react'
import { api, type Source } from '../api'
import ChatMessage from '../components/ChatMessage'
import SourceBadge from '../components/SourceBadge'

interface Message {
  role: 'user' | 'assistant'
  content: string
  sources?: Source[]
  memoriesExtracted?: number
  pendingReview?: boolean
}

export default function Chat() {
  const [messages, setMessages] = useState<Message[]>([
    { role: 'assistant', content: "hey. i'm zara — your second brain. tell me smth, ask me smth, or let's build memory." }
  ])
  const [input, setInput] = useState('')
  const [loading, setLoading] = useState(false)
  const [showSources, setShowSources] = useState(true)
  const [reviewMode, setReviewMode] = useState(false)
  const bottomRef = useRef<HTMLDivElement>(null)
  const inputRef = useRef<HTMLTextAreaElement>(null)

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages])

  const send = async () => {
    const text = input.trim()
    if (!text || loading) return

    setInput('')
    setMessages(prev => [...prev, { role: 'user', content: text }])
    setLoading(true)

    try {
      const res = await api.chat(text, reviewMode)
      setMessages(prev => [
        ...prev,
        {
          role: 'assistant',
          content: res.answer,
          sources: res.sources,
          memoriesExtracted: res.memories_extracted,
          pendingReview: res.pending_review,
        },
      ])
    } catch (e: unknown) {
      const msg = e instanceof Error ? e.message : 'Unknown error'
      setMessages(prev => [
        ...prev,
        { role: 'assistant', content: `Error: ${msg}` },
      ])
    } finally {
      setLoading(false)
    }
  }

  const handleKey = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      send()
    }
  }

  const lastSources = messages.filter(m => m.sources?.length).slice(-1)[0]?.sources ?? []

  return (
    <div className="flex h-full">
      {/* Chat area */}
      <div className="flex-1 flex flex-col">
        {/* Messages */}
        <div className="flex-1 overflow-y-auto px-4 py-4 space-y-4">
          {messages.map((m, i) => (
            <div key={i}>
              <ChatMessage role={m.role} content={m.content} />
              {m.memoriesExtracted != null && m.memoriesExtracted > 0 && (
                <p className="text-xs text-zara-muted mt-1 ml-11">
                  {m.memoriesExtracted} memory{m.memoriesExtracted !== 1 ? 's' : ''} saved
                  {m.pendingReview && ' · pending review'}
                </p>
              )}
            </div>
          ))}
          {loading && (
            <div className="flex gap-3">
              <div className="w-8 h-8 rounded-full bg-zara-border flex items-center justify-center text-sm">🧠</div>
              <div className="bg-zara-surface border border-zara-border rounded-2xl rounded-tl-sm px-4 py-3">
                <span className="animate-pulse text-zara-muted text-sm">Thinking…</span>
              </div>
            </div>
          )}
          <div ref={bottomRef} />
        </div>

        {/* Input */}
        <div className="border-t border-zara-border p-4">
          <div className="flex items-end gap-2">
            <div className="flex-1 bg-zara-surface border border-zara-border rounded-xl overflow-hidden">
              <textarea
                ref={inputRef}
                rows={1}
                value={input}
                onChange={e => setInput(e.target.value)}
                onKeyDown={handleKey}
                placeholder="Message Zara…"
                className="w-full bg-transparent px-4 py-3 text-sm text-slate-200 placeholder-zara-muted
                  resize-none focus:outline-none max-h-32"
                style={{ minHeight: '44px' }}
              />
            </div>
            <button
              onClick={send}
              disabled={!input.trim() || loading}
              className="p-3 rounded-xl bg-zara-accent hover:bg-indigo-500 disabled:opacity-40
                disabled:cursor-not-allowed transition-colors text-white"
            >
              <Send size={16} />
            </button>
          </div>
          <div className="flex items-center gap-3 mt-2 text-xs text-zara-muted">
            <label className="flex items-center gap-1 cursor-pointer select-none">
              <input
                type="checkbox"
                checked={reviewMode}
                onChange={e => setReviewMode(e.target.checked)}
                className="accent-indigo-500"
              />
              Save memories for review
            </label>
          </div>
        </div>
      </div>

      {/* Sources panel */}
      <div
        className={`border-l border-zara-border bg-zara-surface transition-all duration-200 overflow-hidden
          ${showSources ? 'w-64' : 'w-10'}`}
      >
        <button
          onClick={() => setShowSources(v => !v)}
          className="w-full flex items-center gap-2 px-2 py-3 text-xs text-zara-muted hover:text-slate-200
            border-b border-zara-border transition-colors"
        >
          {showSources ? <ChevronRight size={14} /> : <ChevronLeft size={14} />}
          {showSources && <span className="font-medium">Sources</span>}
        </button>
        {showSources && (
          <div className="p-3 space-y-2 overflow-y-auto h-full">
            {lastSources.length === 0 ? (
              <p className="text-xs text-zara-muted">Sources will appear here after you chat.</p>
            ) : (
              lastSources.map((s, i) => <SourceBadge key={i} source={s} />)
            )}
          </div>
        )}
      </div>
    </div>
  )
}
