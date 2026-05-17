'use client'

import { useCallback, useEffect, useRef, useState } from 'react'
import Sidebar from '@/components/Sidebar'
import Header from '@/components/Header'
import ChatWindow from '@/components/ChatWindow'
import InputBar from '@/components/InputBar'
import ErrorBoundary from '@/components/ErrorBoundary'
import ToastContainer from '@/components/Toast'
import { useToast } from '@/lib/useToast'
import type { InputBarHandle } from '@/components/InputBar'
import { useAgent } from '@/lib/useAgent'
import { useConversations } from '@/lib/useConversations'
import { useKeyboardShortcuts } from '@/lib/useKeyboardShortcuts'
import { useAuth } from '@/lib/auth'
import { useGoogleConnect } from '@/lib/useGoogleConnect'
import type { Message } from '@/lib/types'

// Contextual follow-up suggestions based on which tools were used
function getSuggestions(toolRows: Message['toolRows']): string[] {
  const tools = toolRows
    .filter(r => r.type === 'call')
    .map(r => r.text.split('(')[0].trim().toLowerCase())

  const suggestions: string[] = []

  if (tools.some(t => t.includes('read_email') || t.includes('get_email'))) {
    suggestions.push('Reply to this email', 'Trash this email', 'Mark as read')
  }
  if (tools.some(t => t.includes('read_calendar') || t.includes('fetch_calendar'))) {
    suggestions.push('Schedule a new meeting', 'What meetings do I have tomorrow?')
  }
  if (tools.some(t => t.includes('web_search'))) {
    suggestions.push('Search for more details', 'Save this to memory')
  }
  if (tools.some(t => t.includes('create_event'))) {
    suggestions.push('Show my calendar', 'Update the event', 'Add Meet link to event')
  }
  if (tools.some(t => t.includes('send_email') || t.includes('send_reply'))) {
    suggestions.push('Check my inbox', 'Send another email')
  }
  if (tools.some(t => t.includes('list_tasks'))) {
    suggestions.push('Add a new task', 'Complete a task')
  }
  if (tools.some(t => t.includes('create_task'))) {
    suggestions.push('Show my tasks', 'Add another task')
  }
  if (tools.some(t => t.includes('complete_task') || t.includes('update_task'))) {
    suggestions.push('Show my tasks', 'Delete a task')
  }
  if (tools.some(t => t.includes('morning_briefing'))) {
    suggestions.push('Check my follow-ups', 'Show my tasks', 'Latest news about tech')
  }
  if (tools.some(t => t.includes('fetch_news'))) {
    suggestions.push('More news about this', 'Give me my morning briefing')
  }
  if (tools.some(t => t.includes('scan_followups'))) {
    suggestions.push('Create tasks for these', 'Show my tasks', 'Check inbox')
  }
  if (tools.some(t => t.includes('run_routine'))) {
    suggestions.push('Show my routines', 'Run another routine')
  }
  if (tools.some(t => t.includes('email_digest'))) {
    suggestions.push('Morning briefing', 'Check my follow-ups')
  }

  return suggestions.slice(0, 3)
}

export default function Page() {
  const agent = useAgent()
  const convs = useConversations()
  const { authFetch, user, logout, refreshUser } = useAuth()

  const toast = useToast()
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false)
  const [theme, setTheme] = useState<'dark' | 'light'>('dark')
  const [modelLabel, setModelLabel] = useState('Connecting…')
  const [statusClass, setStatusClass] = useState('')

  const inputBarRef = useRef<InputBarHandle>(null)

  // Active message id being streamed
  const streamingIdRef = useRef<string | null>(null)
  // Running token accumulator — avoids stale closure reads
  const tokenBufRef = useRef<string>('')

  useKeyboardShortcuts({
    onNewChat: () => convs.newConversation(),
    onToggleSidebar: () => setSidebarCollapsed(c => !c),
    onFocusInput: () => inputBarRef.current?.focus(),
  })

  // Load theme from localStorage
  useEffect(() => {
    const t = (localStorage.getItem('kafka_theme') as 'dark' | 'light') ?? 'dark'
    setTheme(t)
    document.documentElement.setAttribute('data-theme', t)
  }, [])

  // Status check
  useEffect(() => {
    const check = async () => {
      try {
        const r = await authFetch('/api/status')
        const d = await r.json()
        setModelLabel(d.model ?? 'Unknown')
        setStatusClass(d.status === 'online' ? 'online' : 'offline')
      } catch {
        setStatusClass('offline')
        setModelLabel('Offline')
      }
    }
    check()
    const id = setInterval(check, 20_000)
    return () => clearInterval(id)
  }, [authFetch])

  const toggleTheme = () => {
    const next: 'dark' | 'light' = theme === 'dark' ? 'light' : 'dark'
    setTheme(next)
    document.documentElement.setAttribute('data-theme', next)
    localStorage.setItem('kafka_theme', next)
  }

  const handleSend = useCallback((text: string, file?: File) => {
    if (agent.busy) return

    // Ensure a conversation exists
    const convId = convs.currentId ?? convs.newConversation()

    // Build attachment preview (use data: URL so it persists in localStorage)
    let attachment: Message['attachment'] | undefined
    if (file) {
      const isImage = file.type.startsWith('image/')
      if (isImage) {
        const reader = new FileReader()
        reader.onload = () => {
          attachment = { name: file.name, kind: 'image', dataUrl: reader.result as string }
          addUserAndStream(convId, text, attachment, file)
        }
        reader.readAsDataURL(file)
        return
      }
      attachment = { name: file.name, kind: 'text' }
    }
    addUserAndStream(convId, text, attachment, file)
  }, [agent, convs])

  const addUserAndStream = useCallback((convId: string, text: string, attachment: Message['attachment'] | undefined, file?: File) => {
    // Add user message
    const userMsg: Message = {
      id: `u_${Date.now()}`,
      role: 'user',
      content: text,
      toolRows: [],
      time: new Date().toISOString(),
      attachment,
    }
    convs.addMessage(convId, userMsg)

    // Add empty agent message (will be streamed into)
    const agentId = `a_${Date.now()}`
    streamingIdRef.current = agentId
    tokenBufRef.current = ''
    const agentMsg: Message = {
      id: agentId,
      role: 'agent',
      content: '',
      toolRows: [],
      time: new Date().toISOString(),
      streaming: true,
    }
    convs.addMessage(convId, agentMsg)

    // Stream
    agent.send(text, {
      onToken: (t) => {
        tokenBufRef.current += t
        convs.updateLastAgentMsg(convId, { content: tokenBufRef.current })
      },
      onToolCall: (c) => {
        convs.updateLastAgentMsg(convId, { appendToolRow: { type: 'call', text: c } })
      },
      onToolResult: (c) => {
        convs.updateLastAgentMsg(convId, { appendToolRow: { type: 'result', text: c } })
      },
      onInfo: (c) => {
        convs.updateLastAgentMsg(convId, { appendToolRow: { type: 'info', text: c } })
      },
      onConfirm: (action) => {
        convs.updateLastAgentMsg(convId, {
          confirm: { action, status: 'pending' },
        })
      },
      onError: (c) => {
        convs.updateLastAgentMsg(convId, { content: `⚠ ${c}`, streaming: false })
      },
      onDone: () => {
        // Get the current message's tool rows to generate suggestions
        const currentConv = convs.current
        const lastMsg = currentConv?.msgs[currentConv.msgs.length - 1]
        const suggestions = lastMsg?.toolRows ? getSuggestions(lastMsg.toolRows) : []
        convs.updateLastAgentMsg(convId, { streaming: false, suggestions: suggestions.length > 0 ? suggestions : undefined })
        streamingIdRef.current = null
      },
    }, file)
  }, [agent, convs])

  const handleStop = () => agent.stop()

  const handleConfirm = useCallback(async (approved: boolean) => {
    const convId = convs.currentId
    if (!convId) return
    try {
      await authFetch('/api/chat/confirm', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ approved }),
      })
      convs.updateLastAgentMsg(convId, {
        confirm: {
          action: '',  // keep existing action — only status matters for re-render
          status: approved ? 'approved' : 'denied',
        },
      })
    } catch {
      toast.show('Failed to send confirmation', 'error')
    }
  }, [convs, toast, authFetch])

  // Shared connect flow — popup + postMessage + polling + popup-blocked
  // fallback URL all live in the hook. `google.url` is exposed below in the
  // header banner so users whose popup got blocked can click through manually.
  const google = useGoogleConnect({
    onNotify: (msg, kind) => toast.show(msg, kind),
    onFreePlan: () => { window.location.href = '/plans' },
  })
  const handleConnectGoogle = google.start

  const [clearPending, setClearPending] = useState(false)

  const handleClearMemory = async () => {
    if (clearPending) return
    setClearPending(true)
    try {
      const r = await authFetch('/api/memory', { method: 'DELETE' })
      if (!r.ok) throw new Error(`Server returned ${r.status}`)
      convs.clearAllConversations()
      toast.show('Memory cleared', 'success')
    } catch (e: unknown) {
      toast.show(`Failed to clear memory: ${e instanceof Error ? e.message : e}`, 'error')
    } finally {
      setClearPending(false)
    }
  }

  const handleExport = useCallback((convId: string) => {
    const conv = convs.conversations.find(c => c.id === convId)
    if (!conv) return
    const lines = [
      `# ${conv.title}`,
      `*Exported ${new Date().toLocaleString()}*`,
      '',
    ]
    for (const m of conv.msgs) {
      const role = m.role === 'user' ? '**You**' : '**Kafka**'
      const time = new Date(m.time).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
      lines.push(`### ${role} — ${time}`)
      if (m.attachment) lines.push(`> Attachment: ${m.attachment.name}`)
      if (m.toolRows.length) {
        for (const row of m.toolRows) {
          lines.push(`> [${row.type}] ${row.text}`)
        }
      }
      lines.push(m.content, '')
    }
    const blob = new Blob([lines.join('\n')], { type: 'text/markdown' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `${conv.title.replace(/[^a-zA-Z0-9]/g, '_')}.md`
    a.click()
    URL.revokeObjectURL(url)
    toast.show('Conversation exported', 'success')
  }, [convs.conversations, toast])

  const handleFeedback = useCallback((msgId: string, feedback: 'up' | 'down') => {
    const convId = convs.currentId
    if (!convId) return
    convs.setMessageFeedback(convId, msgId, feedback)
  }, [convs])

  const handleNewConversation = () => {
    convs.newConversation()
  }

  const messages = convs.current?.msgs ?? []
  const chatTitle = convs.current?.title ?? 'AI Assistant'

  return (
    <div className={`app-shell ${sidebarCollapsed ? 'sidebar-collapsed' : ''}`}>

      {/* Sidebar */}
      <Sidebar
        conversations={convs.conversations}
        currentId={convs.currentId}
        onSelect={convs.selectConversation}
        onNew={handleNewConversation}
        onDelete={convs.deleteConversation}
        onRename={convs.renameConversation}
        onPin={convs.pinConversation}
        onExport={handleExport}
        onClearMemory={handleClearMemory}
        onToggleTheme={toggleTheme}
        onConnectGoogle={handleConnectGoogle}
        googleConnected={user?.google_connected}
        userPlan={user?.plan}
        onLogout={logout}
        userName={user?.name}
        theme={theme}
        collapsed={sidebarCollapsed}
        onClose={() => setSidebarCollapsed(true)}
      />

      {/* Main */}
      <div className="app-main">

        {/* Header */}
        <Header
          title={chatTitle}
          modelLabel={modelLabel}
          statusClass={statusClass}
          onToggleSidebar={() => setSidebarCollapsed(c => !c)}
        />

        {/* Google-connect popup-blocked fallback. The hook already toasts,
            but the toast vanishes — this banner keeps the link in front of
            the user until they finish (or dismiss by completing the flow). */}
        {google.status === 'awaiting' && google.url && !user?.google_connected && (
          <div
            style={{
              padding: '10px 16px',
              background: 'var(--surface)',
              borderBottom: '1px solid var(--border)',
              fontFamily: 'var(--font-mono)',
              fontSize: 13,
              color: 'var(--text-2)',
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'center',
              gap: 12,
              flexWrap: 'wrap',
            }}
          >
            <span>
              {google.popupBlocked
                ? 'Browser blocked the Google popup — '
                : 'Waiting for Google authorization — '}
              <a
                href={google.url}
                target="_blank"
                rel="noopener noreferrer"
                style={{ color: 'var(--amber)', textDecoration: 'underline' }}
              >
                open the link manually →
              </a>
            </span>
            <button
              onClick={google.reset}
              style={{
                background: 'transparent',
                border: '1px solid var(--border)',
                color: 'var(--text-3)',
                fontFamily: 'var(--font-mono)',
                fontSize: 12,
                padding: '4px 10px',
                borderRadius: 6,
                cursor: 'pointer',
              }}
            >
              Cancel
            </button>
          </div>
        )}

        {/* Chat */}
        <ErrorBoundary>
          <ChatWindow messages={messages} busy={agent.busy} onChipClick={handleSend} onConfirm={handleConfirm} onFeedback={handleFeedback} onSuggestionClick={handleSend} />
        </ErrorBoundary>

        {/* Input */}
        <InputBar ref={inputBarRef} onSend={handleSend} onStop={handleStop} busy={agent.busy} userPlan={user?.plan} />
      </div>

      <ToastContainer toasts={toast.toasts} onDismiss={toast.dismiss} />
    </div>
  )
}
