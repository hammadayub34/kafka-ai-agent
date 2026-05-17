'use client'

import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { getToken } from './auth'
import type { Conversation, Message, ToolRow } from './types'

/**
 * Conversations hook — API-backed with local state for real-time streaming.
 *
 * Design:
 *  - On mount: fetch conversation list from API (without messages)
 *  - On select: fetch full conversation with messages
 *  - During streaming: update local state only (fast, no network)
 *  - On stream done: sync full message array to API via PUT
 *  - Mutations (rename, pin, delete, new): API call + local state update
 */

function apiFetch(url: string, options?: RequestInit): Promise<Response> {
  const token = getToken()
  return fetch(url, {
    ...options,
    headers: {
      'Content-Type': 'application/json',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...(options?.headers ?? {}),
    },
  })
}

export function useConversations() {
  const [conversations, setConversations] = useState<Conversation[]>([])
  const [currentId, setCurrentId] = useState<string | null>(null)
  const [loaded, setLoaded] = useState(false)

  // Track which conversations have had their messages loaded
  const loadedMsgsRef = useRef<Set<string>>(new Set())
  // Map temp IDs to server IDs (for optimistic creates during streaming)
  const idMapRef = useRef<Map<string, string>>(new Map())

  // ── Load conversation list on mount ───────────────────────────────────────
  useEffect(() => {
    let cancelled = false
    async function load() {
      try {
        const r = await apiFetch('/api/conversations')
        if (!r.ok) throw new Error()
        const list: Array<{
          id: string; title: string; pinned?: boolean;
          createdAt: string; updatedAt?: string;
        }> = await r.json()
        if (cancelled) return

        const convs: Conversation[] = list.map(c => ({
          id: c.id,
          title: c.title,
          msgs: [],  // loaded lazily on select
          createdAt: c.createdAt,
          pinned: c.pinned ?? false,
        }))
        setConversations(convs)

        // Restore last selected or pick first
        if (convs.length > 0) {
          const lastId = localStorage.getItem('kafka_agent_current')
          const match = lastId && convs.find(c => c.id === lastId)
          setCurrentId(match ? lastId : convs[0].id)
        }
      } catch {
        // Offline or not logged in — start empty
      }
      setLoaded(true)
    }
    load()
    return () => { cancelled = true }
  }, [])

  // ── Load messages when selecting a conversation ───────────────────────────
  useEffect(() => {
    if (!currentId || !loaded) return
    localStorage.setItem('kafka_agent_current', currentId)

    // Skip if already loaded
    if (loadedMsgsRef.current.has(currentId)) return

    let cancelled = false
    async function loadMsgs() {
      try {
        const r = await apiFetch(`/api/conversations/${currentId}`)
        if (!r.ok) throw new Error()
        const data = await r.json()
        if (cancelled) return

        loadedMsgsRef.current.add(currentId!)
        setConversations(prev => prev.map(c =>
          c.id === currentId ? { ...c, msgs: data.msgs ?? [] } : c
        ))
      } catch { /* keep empty msgs */ }
    }
    loadMsgs()
    return () => { cancelled = true }
  }, [currentId, loaded])

  // Resolve temp ID → server ID if swap has happened
  const resolveId = useCallback((id: string) => idMapRef.current.get(id) ?? id, [])

  // ── Sync messages to API (called after streaming completes) ───────────────
  const syncMessages = useCallback((convId: string, msgs: Message[]) => {
    const realId = resolveId(convId)
    if (realId.startsWith('conv_')) return  // server ID not ready yet — will sync on next update
    apiFetch(`/api/conversations/${realId}/messages`, {
      method: 'PUT',
      body: JSON.stringify({ messages: msgs }),
    }).catch(() => { /* silent — local state is source of truth during session */ })
  }, [resolveId])

  // ── Actions ───────────────────────────────────────────────────────────────

  const newConversation = useCallback((): string => {
    // Optimistic: add locally, then create via API
    const tempId = `conv_${Date.now()}`
    const conv: Conversation = {
      id: tempId,
      title: 'New conversation',
      msgs: [],
      createdAt: new Date().toISOString(),
    }
    setConversations(prev => [conv, ...prev])
    setCurrentId(tempId)
    loadedMsgsRef.current.add(tempId)

    // Create on server, swap ID
    apiFetch('/api/conversations', {
      method: 'POST',
      body: JSON.stringify({ title: 'New conversation' }),
    }).then(async r => {
      if (!r.ok) return
      const created = await r.json()
      const serverId = created.id
      // Map temp → server so in-flight callbacks resolve correctly
      idMapRef.current.set(tempId, serverId)
      loadedMsgsRef.current.delete(tempId)
      loadedMsgsRef.current.add(serverId)
      setConversations(prev => prev.map(c =>
        c.id === tempId ? { ...c, id: serverId } : c
      ))
      setCurrentId(prev => prev === tempId ? serverId : prev)
    }).catch(() => {})

    return tempId
  }, [])

  const selectConversation = useCallback((id: string) => {
    setCurrentId(id)
  }, [])

  const deleteConversation = useCallback((id: string) => {
    const realId = resolveId(id)
    setConversations(prev => {
      const next = prev.filter(c => c.id !== id)
      setCurrentId(curId => {
        if (curId !== id) return curId
        return next.length > 0 ? next[0].id : null
      })
      return next
    })
    loadedMsgsRef.current.delete(id)
    loadedMsgsRef.current.delete(realId)
    if (!realId.startsWith('conv_')) {
      apiFetch(`/api/conversations/${realId}`, { method: 'DELETE' }).catch(() => {})
    }
  }, [resolveId])

  const addMessage = useCallback((convId: string, msg: Message) => {
    const resolved = resolveId(convId)
    setConversations(prev => prev.map(c => {
      if (c.id !== convId && c.id !== resolved) return c
      const title = c.title === 'New conversation' && msg.role === 'user'
        ? msg.content.slice(0, 56) + (msg.content.length > 56 ? '…' : '')
        : c.title
      return { ...c, title, msgs: [...c.msgs, msg] }
    }))
  }, [resolveId])

  const updateLastAgentMsg = useCallback((
    convId: string,
    patch: Partial<Pick<Message, 'content' | 'streaming' | 'confirm' | 'suggestions'>> & { appendToolRow?: ToolRow }
  ) => {
    const resolved = resolveId(convId)
    setConversations(prev => prev.map(c => {
      if (c.id !== convId && c.id !== resolved) return c
      const msgs = [...c.msgs]
      const lastIdx = msgs.length - 1
      if (lastIdx < 0 || msgs[lastIdx].role !== 'agent') return c
      const last = { ...msgs[lastIdx] }
      if (patch.content !== undefined) last.content = patch.content
      if (patch.streaming !== undefined) last.streaming = patch.streaming
      if (patch.confirm !== undefined) last.confirm = patch.confirm
      if (patch.suggestions !== undefined) last.suggestions = patch.suggestions
      if (patch.appendToolRow) last.toolRows = [...last.toolRows, patch.appendToolRow]
      msgs[lastIdx] = last

      // When streaming finishes, sync to API
      if (patch.streaming === false) {
        syncMessages(convId, msgs)
        // Also update title if it was auto-set
        const realId = resolveId(convId)
        const firstUser = msgs.find(m => m.role === 'user')
        if (firstUser && c.title !== 'New conversation' && !realId.startsWith('conv_')) {
          apiFetch(`/api/conversations/${realId}`, {
            method: 'PATCH',
            body: JSON.stringify({ title: c.title }),
          }).catch(() => {})
        }
      }

      return { ...c, msgs }
    }))
  }, [syncMessages])

  const clearConversationMsgs = useCallback((convId: string) => {
    setConversations(prev => prev.map(c =>
      c.id === convId ? { ...c, msgs: [], title: 'New conversation' } : c
    ))
    syncMessages(convId, [])
  }, [syncMessages])

  const renameConversation = useCallback((id: string, title: string) => {
    const trimmed = title.trim()
    if (!trimmed) return
    setConversations(prev => prev.map(c =>
      c.id === id ? { ...c, title: trimmed } : c
    ))
    const realId = resolveId(id)
    if (!realId.startsWith('conv_')) {
      apiFetch(`/api/conversations/${realId}`, {
        method: 'PATCH',
        body: JSON.stringify({ title: trimmed }),
      }).catch(() => {})
    }
  }, [resolveId])

  const pinConversation = useCallback((id: string) => {
    const realId = resolveId(id)
    setConversations(prev => prev.map(c => {
      if (c.id !== id) return c
      const newPinned = !c.pinned
      if (!realId.startsWith('conv_')) {
        apiFetch(`/api/conversations/${realId}`, {
          method: 'PATCH',
          body: JSON.stringify({ pinned: newPinned }),
        }).catch(() => {})
      }
      return { ...c, pinned: newPinned }
    }))
  }, [resolveId])

  const setMessageFeedback = useCallback((convId: string, msgId: string, feedback: 'up' | 'down') => {
    setConversations(prev => prev.map(c => {
      if (c.id !== convId) return c
      const msgs = c.msgs.map(m =>
        m.id === msgId ? { ...m, feedback: m.feedback === feedback ? undefined : feedback } : m
      )
      // Sync feedback change to API
      syncMessages(convId, msgs)
      return { ...c, msgs }
    }))
  }, [syncMessages])

  const clearAllConversations = useCallback(() => {
    // Delete all conversations from API
    for (const c of conversations) {
      apiFetch(`/api/conversations/${c.id}`, { method: 'DELETE' }).catch(() => {})
    }
    setConversations([])
    setCurrentId(null)
    loadedMsgsRef.current.clear()
    localStorage.removeItem('kafka_agent_current')
  }, [conversations])

  const current = useMemo(
    () => conversations.find(c => c.id === currentId) ?? null,
    [conversations, currentId],
  )

  return {
    conversations,
    current,
    currentId,
    newConversation,
    selectConversation,
    deleteConversation,
    addMessage,
    updateLastAgentMsg,
    clearConversationMsgs,
    renameConversation,
    pinConversation,
    setMessageFeedback,
    clearAllConversations,
  }
}
