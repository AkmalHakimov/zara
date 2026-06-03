import React, { useEffect, useState } from 'react'
import ReactMarkdown from 'react-markdown'
import { RefreshCw } from 'lucide-react'
import { api } from '../api'

const SECTIONS = ['about-me', 'preferences', 'goals', 'current-projects', 'writing-style']

export default function Profile() {
  const [section, setSection] = useState('about-me')
  const [content, setContent] = useState('')
  const [loading, setLoading] = useState(false)
  const [updating, setUpdating] = useState(false)

  const load = async (s: string) => {
    setLoading(true)
    try {
      const data = await api.profile(s)
      setContent(data.content || '*(empty – run "Update with AI" to generate)*')
    } catch {
      setContent('*(error loading section)*')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => { load(section) }, [section])

  const handleUpdate = async () => {
    setUpdating(true)
    try {
      const data = await api.updateProfile(section)
      setContent(data.content || '*(no content returned)*')
    } catch (e: unknown) {
      const msg = e instanceof Error ? e.message : 'Error'
      alert(`Update failed: ${msg}`)
    } finally {
      setUpdating(false)
    }
  }

  return (
    <div className="h-full flex flex-col">
      {/* Header */}
      <div className="border-b border-zara-border px-6 py-4 flex items-center justify-between">
        <div>
          <h1 className="font-semibold text-lg">Profile</h1>
          <p className="text-xs text-zara-muted">AI-maintained profile sections</p>
        </div>
        <button
          onClick={handleUpdate}
          disabled={updating}
          className="flex items-center gap-2 text-xs px-3 py-1.5 rounded-lg bg-zara-accent
            hover:bg-indigo-500 text-white transition-colors disabled:opacity-50"
        >
          <RefreshCw size={12} className={updating ? 'animate-spin' : ''} />
          {updating ? 'Updating…' : 'Update with AI'}
        </button>
      </div>

      {/* Tabs */}
      <div className="flex gap-1 px-6 pt-4 flex-wrap">
        {SECTIONS.map(s => (
          <button
            key={s}
            onClick={() => setSection(s)}
            className={`px-3 py-1.5 rounded-lg text-sm transition-colors capitalize
              ${section === s
                ? 'bg-zara-accent text-white'
                : 'text-zara-muted hover:text-slate-200 hover:bg-zara-border'}`}
          >
            {s.replace(/-/g, ' ')}
          </button>
        ))}
      </div>

      {/* Content */}
      <div className="flex-1 overflow-y-auto p-6">
        {loading ? (
          <p className="text-sm text-zara-muted animate-pulse">Loading…</p>
        ) : (
          <div className="prose prose-invert prose-sm max-w-3xl">
            <ReactMarkdown>{content}</ReactMarkdown>
          </div>
        )}
      </div>
    </div>
  )
}
