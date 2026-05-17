'use client'

import { KeyboardEvent, useEffect, useImperativeHandle, forwardRef, useRef, useState } from 'react'
import s from './InputBar.module.css'

const ACCEPTED_TYPES = 'image/*,.txt,.md,.csv,.json,.yaml,.yml,.py,.js,.ts,.jsx,.tsx,.html,.css,.xml,.sh,.pdf'

// Slash commands: /command → prefix that routes the message
const SLASH_COMMANDS: Record<string, { prefix: string; hint: string }> = {
  '/email':    { prefix: 'Show my unread emails', hint: 'Check inbox' },
  '/send':     { prefix: 'Send an email to ', hint: 'Send email' },
  '/cal':      { prefix: 'What meetings do I have this week?', hint: 'View calendar' },
  '/schedule': { prefix: 'Schedule a meeting ', hint: 'Create event' },
  '/search':   { prefix: 'Search for ', hint: 'Web search' },
  '/drive':    { prefix: 'Show my Google Drive files', hint: 'Browse Drive' },
  '/docs':     { prefix: 'Show my recent Google Docs', hint: 'List Docs' },
  '/sheets':   { prefix: 'Show my recent Google Sheets', hint: 'List Sheets' },
  '/contacts': { prefix: 'Show my contacts', hint: 'List contacts' },
  '/tasks':    { prefix: 'Show my tasks', hint: 'List tasks' },
  '/meet':     { prefix: 'Schedule a Google Meet with ', hint: 'Google Meet' },
  '/briefing': { prefix: 'Give me my morning briefing', hint: 'Morning briefing' },
  '/news':     { prefix: 'Latest news about ', hint: 'News search' },
  '/digest':   { prefix: 'Give me an email digest', hint: 'Email digest' },
  '/prep':     { prefix: 'Prep me for my next meeting', hint: 'Meeting prep' },
  '/routine':  { prefix: 'Run my routine ', hint: 'Run routine' },
  '/followups': { prefix: 'Check my follow-ups', hint: 'Scan follow-ups' },
  '/youtube':  { prefix: 'Search YouTube for ', hint: 'YouTube search' },
  '/url':      { prefix: 'Read and summarize this URL: ', hint: 'Fetch URL' },
  '/code':     { prefix: 'Run this Python code:\n', hint: 'Run code' },
  '/remember': { prefix: 'Remember that ', hint: 'Save to memory' },
  '/recall':   { prefix: 'What do you remember about ', hint: 'Search memory' },
}

const QUICK_ACTIONS = [
  {
    label: '🔍 Search',
    id: 'search',
    items: [
      { icon: '🌐', title: 'Web search', sub: 'Search anything on the internet', fill: 'Search for ' },
      { icon: '🌤', title: 'Weather', sub: 'Current weather for any city', fill: 'What is the weather in ' },
      { icon: '📰', title: 'News', sub: 'Latest news on a topic', fill: 'Latest news about ' },
    ],
  },
  {
    label: '📧 Email',
    id: 'email',
    items: [
      { icon: '📥', title: 'Check inbox', sub: 'Show recent / unread emails', fill: 'Show my unread emails' },
      { icon: '✉',  title: 'Send email', sub: 'Compose a new email', fill: 'Send an email to ' },
      { icon: '↩',  title: 'Reply', sub: 'Reply to an email thread', fill: 'Reply to the latest email from ' },
      { icon: '🗑',  title: 'Trash email', sub: 'Move an email to trash', fill: 'Trash the email from ' },
    ],
  },
  {
    label: '📅 Calendar',
    id: 'calendar',
    items: [
      { icon: '👁',  title: 'View schedule', sub: 'See upcoming events', fill: 'What meetings do I have this week?' },
      { icon: '➕',  title: 'Create event', sub: 'Schedule a new meeting', fill: 'Schedule a meeting ' },
      { icon: '✏',  title: 'Update event', sub: 'Reschedule or edit an event', fill: 'Update the event ' },
      { icon: '🗑',  title: 'Delete event', sub: 'Remove a calendar event', fill: 'Delete the event ' },
    ],
  },
  {
    label: '📋 Tasks',
    id: 'tasks',
    items: [
      { icon: '📋', title: 'My tasks',       sub: 'View pending and completed tasks',   fill: 'Show my tasks' },
      { icon: '➕', title: 'Add task',       sub: 'Create a new task with due date',    fill: 'Add a task: ' },
      { icon: '✅', title: 'Complete task',  sub: 'Mark a task as done',                fill: 'Complete the task ' },
      { icon: '✏',  title: 'Update task',   sub: 'Change title, notes, or due date',   fill: 'Update the task ' },
      { icon: '🗑',  title: 'Delete task',   sub: 'Remove a task from the list',        fill: 'Delete the task ' },
    ],
  },
  {
    label: '📹 Meet',
    id: 'meet',
    items: [
      { icon: '📹', title: 'New Meet',        sub: 'Schedule event with Google Meet',   fill: 'Schedule a Google Meet with ' },
      { icon: '🔗', title: 'Add Meet link',   sub: 'Add Meet to an existing event',     fill: 'Add a Google Meet link to the event ' },
      { icon: '👥', title: 'Meet + invite',   sub: 'Create meeting and invite people',  fill: 'Schedule a meeting with video call for ' },
    ],
  },
  {
    label: '📂 Drive',
    id: 'drive',
    items: [
      { icon: '📂', title: 'Browse files',   sub: 'List recent Drive files',           fill: 'Show my Google Drive files' },
      { icon: '📄', title: 'My Docs',        sub: 'List recent Google Docs',           fill: 'Show my recent Google Docs' },
      { icon: '📊', title: 'My Sheets',      sub: 'List recent Google Sheets',         fill: 'Show my recent Google Sheets' },
      { icon: '🔗', title: 'Share file',     sub: 'Share a file with someone',         fill: 'Share the file ' },
      { icon: '📁', title: 'New folder',     sub: 'Create a folder in Drive',          fill: 'Create a Drive folder called ' },
    ],
  },
  {
    label: '👥 Contacts',
    id: 'contacts',
    items: [
      { icon: '👥', title: 'List contacts',  sub: 'Show all Google contacts',          fill: 'Show my contacts' },
      { icon: '🔍', title: 'Find contact',   sub: 'Search by name or email',           fill: 'Find contact ' },
      { icon: '➕', title: 'Add contact',    sub: 'Create a new contact',              fill: 'Create a contact for ' },
    ],
  },
  {
    label: '☀ Briefing',
    id: 'briefing',
    items: [
      { icon: '☀', title: 'Morning briefing', sub: 'Weather + emails + calendar + tasks + news', fill: 'Give me my morning briefing' },
      { icon: '📧', title: 'Email briefing',   sub: 'Send briefing to your email now',           fill: 'Email me my morning briefing' },
      { icon: '📰', title: 'News briefing',    sub: 'Latest headlines on any topic',             fill: 'Latest news about ' },
      { icon: '🔔', title: 'Follow-ups',       sub: 'Scan emails for commitments',               fill: 'Check my follow-ups' },
    ],
  },
  {
    label: '⚡ Routines',
    id: 'routines',
    items: [
      { icon: '▶',  title: 'Run routine',    sub: 'Execute a saved routine',   fill: 'Run my routine ' },
      { icon: '➕', title: 'Create routine', sub: 'Define a new automation',   fill: 'Create a routine called ' },
      { icon: '📋', title: 'My routines',    sub: 'List all saved routines',   fill: 'Show my routines' },
      { icon: '🗑',  title: 'Delete routine', sub: 'Remove a saved routine',   fill: 'Delete the routine ' },
    ],
  },
  {
    label: '💾 Memory',
    id: 'memory',
    items: [
      { icon: '🔍', title: 'Search memory', sub: 'Find past conversations', fill: 'What do you remember about ' },
    ],
  },
]

// Quick action groups that require Pro plan (free users can't use these)
const PRO_ONLY_GROUPS = new Set(['email', 'calendar', 'tasks', 'meet', 'drive', 'contacts', 'briefing', 'routines'])

type Props = {
  onSend: (msg: string, file?: File) => void
  onStop: () => void
  busy: boolean
  userPlan?: 'free' | 'pro'
}

export type InputBarHandle = { focus: () => void }

const InputBar = forwardRef<InputBarHandle, Props>(function InputBar({ onSend, onStop, busy, userPlan }, ref) {
  const [value, setValue] = useState('')
  const [openId, setOpenId] = useState<string | null>(null)
  const [file, setFile] = useState<File | null>(null)
  const [filePreview, setFilePreview] = useState<string | null>(null)
  const textRef = useRef<HTMLTextAreaElement>(null)
  const fileRef = useRef<HTMLInputElement>(null)
  const toolbarRef = useRef<HTMLDivElement>(null)

  const [listening, setListening] = useState(false)
  const recognitionRef = useRef<SpeechRecognition | null>(null)

  useImperativeHandle(ref, () => ({ focus: () => textRef.current?.focus() }))

  // Close dropdown on outside click
  useEffect(() => {
    if (!openId) return
    const handler = (e: MouseEvent) => {
      if (toolbarRef.current && !toolbarRef.current.contains(e.target as Node)) {
        setOpenId(null)
      }
    }
    document.addEventListener('mousedown', handler)
    return () => document.removeEventListener('mousedown', handler)
  }, [openId])

  const [slashHint, setSlashHint] = useState<string | null>(null)

  const submit = () => {
    let msg = value.trim()
    if (!msg && !file) return

    // Slash command handling
    const firstSpace = msg.indexOf(' ')
    const cmd = firstSpace > 0 ? msg.slice(0, firstSpace) : msg
    const slash = SLASH_COMMANDS[cmd.toLowerCase()]
    if (slash) {
      const rest = firstSpace > 0 ? msg.slice(firstSpace + 1).trim() : ''
      if (slash.prefix.endsWith(' ') && rest) {
        msg = slash.prefix + rest
      } else if (!slash.prefix.endsWith(' ')) {
        msg = rest ? `${slash.prefix} ${rest}` : slash.prefix
      } else {
        // Partial: put in input for user to complete
        setValue(slash.prefix)
        setSlashHint(null)
        textRef.current?.focus()
        return
      }
    }

    setValue('')
    setSlashHint(null)
    if (textRef.current) textRef.current.style.height = 'auto'
    const f = file ?? undefined
    setFile(null)
    setFilePreview(null)
    onSend(msg || ' ', f)
  }

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const f = e.target.files?.[0]
    if (!f) return
    if (filePreview) URL.revokeObjectURL(filePreview)
    setFile(f)
    if (f.type.startsWith('image/')) {
      setFilePreview(URL.createObjectURL(f))
    } else {
      setFilePreview(null)
    }
    e.target.value = ''
    textRef.current?.focus()
  }

  const removeFile = () => {
    if (filePreview) URL.revokeObjectURL(filePreview)
    setFile(null)
    setFilePreview(null)
  }

  const handleKey = (e: KeyboardEvent) => {
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); submit() }
  }

  const handleInput = () => {
    const el = textRef.current
    if (!el) return
    el.style.height = 'auto'
    el.style.height = Math.min(el.scrollHeight, 180) + 'px'
  }

  const toggleVoice = () => {
    if (listening && recognitionRef.current) {
      recognitionRef.current.stop()
      setListening(false)
      return
    }
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition
    if (!SR) return
    const rec = new SR()
    rec.lang = 'en-US'
    rec.interimResults = false
    rec.continuous = false
    rec.onresult = (e: SpeechRecognitionEvent) => {
      const transcript = e.results[0][0].transcript
      setValue(prev => prev + transcript)
      setListening(false)
    }
    rec.onerror = () => setListening(false)
    rec.onend = () => setListening(false)
    recognitionRef.current = rec
    rec.start()
    setListening(true)
  }

  // Show matching slash commands as user types
  const matchingSlash = value.startsWith('/')
    ? Object.entries(SLASH_COMMANDS).filter(([cmd]) => cmd.startsWith(value.split(' ')[0].toLowerCase()))
    : []

  const fill = (text: string) => {
    setOpenId(null)
    const trimmed = text.trim()
    if (!trimmed) return

    if (!text.endsWith(' ')) {
      // Complete command — send immediately
      onSend(trimmed)
    } else {
      // Partial prompt — put in input for user to complete
      setValue(text)
      textRef.current?.focus()
    }
  }

  return (
    <div className={s.wrap}>
      {/* Quick action dropdowns */}
      <div ref={toolbarRef} className={s.toolbar}>
        {QUICK_ACTIONS.map(group => {
          const locked = userPlan === 'free' && PRO_ONLY_GROUPS.has(group.id)
          return (
            <div key={group.id} className={s.qaGroup}>
              <button
                className={`${s.qaBtn} ${openId === group.id ? s.qaActive : ''} ${locked ? s.qaLocked : ''}`}
                onClick={() => {
                  if (locked) {
                    window.location.href = '/plans'
                    return
                  }
                  setOpenId(o => o === group.id ? null : group.id)
                }}
                title={locked ? 'Upgrade to Pro to use this feature' : undefined}
              >
                {locked && <span className={s.qaLockIcon}>🔒</span>}
                {group.label}
              </button>
              {openId === group.id && !locked && (
                <div className={s.dropdown}>
                  {group.items.map((item, i) => (
                    <button key={i} className={s.dropItem} onClick={() => fill(item.fill)}>
                      <span className={s.dropIcon}>{item.icon}</span>
                      <div className={s.dropText}>
                        <span className={s.dropTitle}>{item.title}</span>
                        <span className={s.dropSub}>{item.sub}</span>
                      </div>
                    </button>
                  ))}
                </div>
              )}
            </div>
          )
        })}
      </div>

      {/* File preview */}
      {file && (
        <div className={s.filePreview}>
          {filePreview
            ? <img src={filePreview} alt={file.name} className={s.fileThumb} />
            : <span className={s.fileIcon}>📄</span>
          }
          <span className={s.fileName}>{file.name}</span>
          <button className={s.fileRemove} onClick={removeFile} title="Remove file">✕</button>
        </div>
      )}

      {/* Slash command autocomplete */}
      {matchingSlash.length > 0 && value.startsWith('/') && !value.includes(' ') && (
        <div className={s.slashMenu}>
          {matchingSlash.map(([cmd, { hint }]) => (
            <button
              key={cmd}
              className={s.slashItem}
              onMouseDown={(e) => { e.preventDefault(); setValue(cmd + ' '); textRef.current?.focus() }}
            >
              <span className={s.slashCmd}>{cmd}</span>
              <span className={s.slashHint}>{hint}</span>
            </button>
          ))}
        </div>
      )}

      {/* Input box */}
      <div className={`${s.inputBox} ${busy ? s.inputBusy : ''}`}>
        <input
          ref={fileRef}
          type="file"
          accept={ACCEPTED_TYPES}
          className={s.fileInput}
          onChange={handleFileChange}
        />
        <button
          className={s.attachBtn}
          onClick={() => fileRef.current?.click()}
          title="Attach file or image"
          disabled={busy}
        >
          <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">
            <path d="M13.5 7.5l-5.5 5.5a4 4 0 01-5.66-5.66l6-6a2.5 2.5 0 013.54 3.54l-6 6a1 1 0 01-1.42-1.42l5.5-5.5"/>
          </svg>
        </button>
        <button
          className={`${s.attachBtn} ${listening ? s.micActive : ''}`}
          onClick={toggleVoice}
          title={listening ? 'Stop listening' : 'Voice input'}
          disabled={busy}
        >
          <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">
            <rect x="5" y="1" width="6" height="9" rx="3"/>
            <path d="M3 7a5 5 0 0010 0"/>
            <line x1="8" y1="12" x2="8" y2="15"/>
          </svg>
        </button>
        <textarea
          ref={textRef}
          className={s.textarea}
          rows={1}
          placeholder="Message Kafka…"
          value={value}
          onChange={e => { setValue(e.target.value); handleInput() }}
          onKeyDown={handleKey}
          disabled={busy && value === '' && !file}
        />
        <button
          className={`${s.sendBtn} ${busy ? s.stopBtn : ''}`}
          onClick={busy ? onStop : submit}
          title={busy ? 'Stop' : 'Send (Enter)'}
        >
          {busy
            ? <svg width="12" height="12" viewBox="0 0 12 12" fill="currentColor"><rect x="1" y="1" width="10" height="10" rx="2"/></svg>
            : <svg width="14" height="14" viewBox="0 0 14 14" fill="none"><path d="M12 7L2 2l2.5 5L2 12l10-5Z" fill="currentColor"/></svg>
          }
        </button>
      </div>

      <p className={s.hint}>Enter to send · Shift+Enter for new line · Ctrl+N new chat · Type / for commands</p>
    </div>
  )
})

export default InputBar
