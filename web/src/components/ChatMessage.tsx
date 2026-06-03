import React from 'react'
import ReactMarkdown from 'react-markdown'

interface Props {
  role: 'user' | 'assistant'
  content: string
}

export default function ChatMessage({ role, content }: Props) {
  const isUser = role === 'user'
  return (
    <div className={`flex gap-3 ${isUser ? 'flex-row-reverse' : 'flex-row'}`}>
      <div className="w-8 h-8 rounded-full flex-shrink-0 flex items-center justify-center text-sm select-none
        bg-zara-border">
        {isUser ? '👤' : '🧠'}
      </div>
      <div
        className={`max-w-[75%] rounded-2xl px-4 py-3 text-sm leading-relaxed prose prose-invert prose-sm max-w-none
          ${isUser
            ? 'bg-zara-accent text-white rounded-tr-sm'
            : 'bg-zara-surface border border-zara-border rounded-tl-sm'
          }`}
      >
        {isUser ? (
          <p className="m-0">{content}</p>
        ) : (
          <ReactMarkdown>{content}</ReactMarkdown>
        )}
      </div>
    </div>
  )
}
