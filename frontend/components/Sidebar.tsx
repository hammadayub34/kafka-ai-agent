'use client'

import { useState, useRef, useEffect } from 'react'
import Link from 'next/link'
import type { Conversation } from '@/lib/types'
import s from './Sidebar.module.css'

type Props = {
  conversations: Conversation[]
  currentId: string | null
  onSelect: (id: string) => void
  onNew: () => void
  onDelete: (id: string) => void
  onRename: (id: string, title: string) => void
  onPin: (id: string) => void
  onExport: (id: string) => void
  onClearMemory: () => void
  onToggleTheme: () => void
  onConnectGoogle?: () => void
  googleConnected?: boolean
  userPlan?: 'free' | 'pro'
  onLogout?: () => void
  userName?: string
  theme: 'dark' | 'light'
  collapsed: boolean
  onClose?: () => void
}

function groupByDate(convs: Conversation[]) {
  const groups: Record<string, Conversation[]> = {}
  const now = new Date()
  const todayStr = now.toDateString()
  const yestStr = new Date(now.getTime() - 864e5).toDateString()

  for (const c of convs) {
    const d = new Date(c.createdAt).toDateString()
    const label = d === todayStr ? 'Today' : d === yestStr ? 'Yesterday' : 'Earlier'
    ;(groups[label] ??= []).push(c)
  }
  return groups
}

export default function Sidebar({
  conversations, currentId, onSelect, onNew, onDelete, onRename,
  onPin, onExport, onClearMemory, onToggleTheme, onConnectGoogle, googleConnected,
  userPlan, onLogout, userName, theme, collapsed, onClose,
}: Props) {
  const [search, setSearch] = useState('')
  const [editingId, setEditingId] = useState<string | null>(null)
  const [editValue, setEditValue] = useState('')
  const editRef = useRef<HTMLInputElement>(null)

  useEffect(() => {
    if (editingId) editRef.current?.focus()
  }, [editingId])

  const startRename = (id: string, title: string) => {
    setEditingId(id)
    setEditValue(title)
  }

  const commitRename = () => {
    if (editingId && editValue.trim()) {
      onRename(editingId, editValue.trim())
    }
    setEditingId(null)
  }

  const filtered = search
    ? conversations.filter(c => {
        const q = search.toLowerCase()
        if (c.title.toLowerCase().includes(q)) return true
        return c.msgs.some(m => m.content.toLowerCase().includes(q))
      })
    : conversations

  // Pinned conversations always first
  const pinned = filtered.filter(c => c.pinned)
  const unpinned = filtered.filter(c => !c.pinned)
  const groups = groupByDate(unpinned)
  const groupOrder = ['Today', 'Yesterday', 'Earlier']

  const selectAndClose = (id: string) => {
    onSelect(id)
    onClose?.()
  }

  return (
    <>
    {!collapsed && onClose && <div className={s.backdrop} onClick={onClose} />}
    <aside className={`${s.sidebar} ${collapsed ? s.collapsed : ''}`}>
      <div className={s.top}>
        <div className={s.brand}>
          <span className={s.brandMark}>✦</span>
          <span className={s.brandName}>Kafka</span>
        </div>
        <button className={s.newBtn} onClick={onNew} title="New conversation (Ctrl+N)">
          <svg width="14" height="14" viewBox="0 0 14 14" fill="none">
            <path d="M7 1v12M1 7h12" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round"/>
          </svg>
          <span>New chat</span>
        </button>
      </div>

      <div className={s.searchWrap}>
        <svg className={s.searchIcon} width="13" height="13" viewBox="0 0 13 13" fill="none">
          <circle cx="5.5" cy="5.5" r="4" stroke="currentColor" strokeWidth="1.4"/>
          <path d="M9 9l2.5 2.5" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round"/>
        </svg>
        <input
          className={s.searchInput}
          type="text"
          placeholder="Search…"
          value={search}
          onChange={e => setSearch(e.target.value)}
        />
      </div>

      <nav className={s.convList}>
        {pinned.length > 0 && (
          <div>
            <div className={s.groupLabel}>Pinned</div>
            {pinned.map(c => (
              <div
                key={c.id}
                className={`${s.convItem} ${c.id === currentId ? s.active : ''}`}
                onClick={() => selectAndClose(c.id)}
                onDoubleClick={() => startRename(c.id, c.title)}
              >
                {editingId === c.id ? (
                  <input
                    ref={editRef}
                    className={s.renameInput}
                    value={editValue}
                    onChange={e => setEditValue(e.target.value)}
                    onBlur={commitRename}
                    onKeyDown={e => {
                      if (e.key === 'Enter') commitRename()
                      if (e.key === 'Escape') setEditingId(null)
                    }}
                    onClick={e => e.stopPropagation()}
                  />
                ) : (
                  <span className={s.convTitle}>📌 {c.title}</span>
                )}
                <div className={s.convActions}>
                  <button className={s.iconBtn} onClick={e => { e.stopPropagation(); onPin(c.id) }} title="Unpin">📌</button>
                  <button className={s.iconBtn} onClick={e => { e.stopPropagation(); onExport(c.id) }} title="Export">↓</button>
                  <button className={s.delBtn} onClick={e => { e.stopPropagation(); onDelete(c.id) }} title="Delete">×</button>
                </div>
              </div>
            ))}
          </div>
        )}
        {groupOrder.map(label => {
          const convs = groups[label]
          if (!convs?.length) return null
          return (
            <div key={label}>
              <div className={s.groupLabel}>{label}</div>
              {convs.map(c => (
                <div
                  key={c.id}
                  className={`${s.convItem} ${c.id === currentId ? s.active : ''}`}
                  onClick={() => selectAndClose(c.id)}
                  onDoubleClick={() => startRename(c.id, c.title)}
                >
                  {editingId === c.id ? (
                    <input
                      ref={editRef}
                      className={s.renameInput}
                      value={editValue}
                      onChange={e => setEditValue(e.target.value)}
                      onBlur={commitRename}
                      onKeyDown={e => {
                        if (e.key === 'Enter') commitRename()
                        if (e.key === 'Escape') setEditingId(null)
                      }}
                      onClick={e => e.stopPropagation()}
                    />
                  ) : (
                    <span className={s.convTitle}>{c.title}</span>
                  )}
                  <div className={s.convActions}>
                    <button className={s.iconBtn} onClick={e => { e.stopPropagation(); onPin(c.id) }} title="Pin">📌</button>
                    <button className={s.iconBtn} onClick={e => { e.stopPropagation(); onExport(c.id) }} title="Export">↓</button>
                    <button className={s.delBtn} onClick={e => { e.stopPropagation(); onDelete(c.id) }} title="Delete">×</button>
                  </div>
                </div>
              ))}
            </div>
          )
        })}
        {filtered.length === 0 && (
          <p className={s.empty}>No conversations</p>
        )}
      </nav>

      <div className={s.bottom}>
        <Link href="/dashboard" className={s.actionBtn}>
          <span>🏠</span>
          <span>Dashboard</span>
        </Link>
        <Link href="/analytics" className={s.actionBtn}>
          <span>📊</span>
          <span>Analytics</span>
        </Link>
        <Link href="/settings" className={s.actionBtn}>
          <span>⚙</span>
          <span>Settings</span>
        </Link>
        {onConnectGoogle && !googleConnected && userPlan === 'free' && (
          <Link href="/plans" className={`${s.actionBtn} ${s.upgrade}`}>
            <span>🔒</span>
            <span>Upgrade for Google</span>
          </Link>
        )}
        {onConnectGoogle && !googleConnected && userPlan !== 'free' && (
          <button className={`${s.actionBtn} ${s.google}`} onClick={onConnectGoogle}>
            <span>🔗</span>
            <span>Connect Google</span>
          </button>
        )}
        {googleConnected && (
          <span className={`${s.actionBtn} ${s.googleOk}`}>
            <span>✓</span>
            <span>Google connected</span>
          </span>
        )}
        <button className={s.actionBtn} onClick={onToggleTheme}>
          <span>{theme === 'dark' ? '☀' : '🌙'}</span>
          <span>{theme === 'dark' ? 'Light mode' : 'Dark mode'}</span>
        </button>
        {userPlan === 'free' && (
          <Link href="/plans" className={s.planRow}>
            <span className={s.planName}>Free plan</span>
            <span className={s.planUpgrade}>Upgrade to Pro →</span>
          </Link>
        )}
        {userPlan === 'pro' && (
          <Link href="/plans" className={s.planRow}>
            <span className={s.planNamePro}>Pro plan</span>
          </Link>
        )}
        {onLogout && (
          <div className={s.userRow}>
            {userName && <span className={s.userName}>{userName}</span>}
            <button className={`${s.actionBtn} ${s.danger}`} onClick={onLogout}>
              <span>&#x2192;</span>
              <span>Sign out</span>
            </button>
          </div>
        )}
      </div>
    </aside>
    </>
  )
}
