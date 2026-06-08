import React from 'react'
import { NavLink } from 'react-router-dom'
import { MessageSquare, Share2, Archive, User, Wrench } from 'lucide-react'
import { isMiniApp } from '../api'

const nav = [
  { to: '/',         icon: MessageSquare, label: 'Chat'      },
  { to: '/graph',    icon: Share2,        label: 'Graph'     },
  { to: '/memories', icon: Archive,       label: 'Memories'  },
  { to: '/profile',  icon: User,          label: 'Profile'   },
  { to: '/tools',    icon: Wrench,        label: 'Tools'     },
]

export default function Layout({ children }: { children: React.ReactNode }) {
  if (isMiniApp()) {
    return (
      <div className="w-screen h-screen bg-zara-bg text-slate-200 overflow-hidden">
        {children}
      </div>
    )
  }

  return (
    <div className="flex h-screen bg-zara-bg text-slate-200 overflow-hidden">
      {/* Sidebar */}
      <aside className="w-16 flex flex-col items-center gap-1 py-4 bg-zara-surface border-r border-zara-border">
        <div className="text-2xl mb-4 select-none">🧠</div>
        {nav.map(({ to, icon: Icon, label }) => (
          <NavLink
            key={to}
            to={to}
            end={to === '/'}
            title={label}
            className={({ isActive }) =>
              `flex flex-col items-center gap-1 p-2 rounded-lg w-12 transition-colors text-xs ` +
              (isActive
                ? 'bg-zara-accent text-white'
                : 'text-zara-muted hover:text-slate-200 hover:bg-zara-border')
            }
          >
            <Icon size={18} />
            <span className="text-[9px] leading-none">{label}</span>
          </NavLink>
        ))}
      </aside>

      {/* Main content */}
      <main className="flex-1 overflow-hidden">{children}</main>
    </div>
  )
}
