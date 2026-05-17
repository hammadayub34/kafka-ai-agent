'use client'

import { useState, useEffect } from 'react'
import type { ToolRow } from '@/lib/types'
import { safeMarkdown } from '@/lib/safeMarkdown'
import s from './ToolPanel.module.css'

const TOOL_META: Record<string, { icon: string; label: string }> = {
  // Gmail
  web_search:        { icon: '🔍', label: 'Web Search' },
  read_emails:       { icon: '📧', label: 'Read Emails' },
  send_email:        { icon: '✉',  label: 'Send Email' },
  send_reply:        { icon: '↩',  label: 'Reply' },
  trash_email:       { icon: '🗑', label: 'Trash Email' },
  get_email_detail:  { icon: '📨', label: 'Email Detail' },
  get_unread_count:  { icon: '🔢', label: 'Unread Count' },
  mark_email_read:   { icon: '✓',  label: 'Mark Read' },
  mark_email_unread: { icon: '◎',  label: 'Mark Unread' },
  // Calendar
  read_calendar:     { icon: '📅', label: 'Calendar' },
  create_event:      { icon: '➕', label: 'Create Event' },
  update_event:      { icon: '✏', label: 'Update Event' },
  delete_event:      { icon: '🗑', label: 'Delete Event' },
  // Drive
  list_files:        { icon: '📂', label: 'Drive Files' },
  file_info:         { icon: '📋', label: 'File Info' },
  create_folder:     { icon: '📁', label: 'Create Folder' },
  share_item:        { icon: '🔗', label: 'Share' },
  // Docs
  list_docs:         { icon: '📄', label: 'List Docs' },
  read_doc:          { icon: '📖', label: 'Read Doc' },
  create_doc:        { icon: '📝', label: 'Create Doc' },
  append_to_doc:     { icon: '✍',  label: 'Append to Doc' },
  // Sheets
  list_sheets:       { icon: '📊', label: 'List Sheets' },
  read_sheet:        { icon: '📊', label: 'Read Sheet' },
  write_sheet:       { icon: '✏', label: 'Write Sheet' },
  append_rows:       { icon: '➕', label: 'Append Rows' },
  create_sheet:      { icon: '📊', label: 'Create Sheet' },
  // Contacts
  list_contacts:     { icon: '👥', label: 'List Contacts' },
  search_contacts:   { icon: '🔍', label: 'Search Contacts' },
  contact_detail:    { icon: '👤', label: 'Contact Detail' },
  create_contact:    { icon: '➕', label: 'New Contact' },
  // Memory
  save_memory:       { icon: '🧠', label: 'Save Memory' },
  recall_memory:     { icon: '💭', label: 'Recall Memory' },
  list_memories:     { icon: '🗄', label: 'List Memories' },
  delete_memory:     { icon: '🗑', label: 'Delete Memory' },
  memory_stats:      { icon: '📊', label: 'Memory Stats' },
}

function toolMeta(name: string) {
  return TOOL_META[name] ?? { icon: '⚙', label: name.replace(/_/g, ' ') }
}

function extractName(callText: string): string {
  return callText.match(/^([a-z_]+)\s*[\(\{]/)?.[1] ?? callText.split('(')[0].trim()
}

function formatArgs(callText: string): string {
  const m = callText.match(/\((\{[\s\S]*)/)
  if (!m) return ''
  let raw = m[1]
  if (raw.endsWith(')')) raw = raw.slice(0, -1)
  try {
    const json = raw
      .replace(/'/g, '"')
      .replace(/\bTrue\b/g, 'true')
      .replace(/\bFalse\b/g, 'false')
      .replace(/\bNone\b/g, 'null')
    const obj = JSON.parse(json)
    return Object.entries(obj)
      .map(([k, v]) => `${k}  ${JSON.stringify(v)}`)
      .join('\n')
  } catch {
    return raw.replace(/^\{|\}$/g, '').trim()
  }
}

type Group = { id: number; call: ToolRow; result: ToolRow | null; live: boolean }

function buildGroups(rows: ToolRow[], streaming?: boolean): Group[] {
  const out: Group[] = []
  let id = 0
  for (let i = 0; i < rows.length; i++) {
    const r = rows[i]
    if (r.type !== 'call') continue
    const next = rows[i + 1]
    if (next?.type === 'result') {
      out.push({ id: id++, call: r, result: next, live: false })
      i++
    } else {
      out.push({ id: id++, call: r, result: null, live: !!streaming })
    }
  }
  return out
}

export default function ToolPanel({ rows, streaming }: { rows: ToolRow[]; streaming?: boolean }) {
  const [panelOpen, setPanelOpen] = useState(false)
  const [openGroups, setOpenGroups] = useState<Record<number, boolean>>({})

  const groups = buildGroups(rows, streaming)

  // Auto-open panel when a tool is called during streaming
  useEffect(() => {
    if (streaming && rows.length > 0) setPanelOpen(true)
  }, [streaming, rows.length])

  const toggleGroup = (id: number) =>
    setOpenGroups(prev => ({ ...prev, [id]: prev[id] === false ? true : false }))

  // Default: groups open
  const isOpen = (id: number) => openGroups[id] !== false

  if (groups.length === 0) return null

  return (
    <div className={s.panel}>

      {/* ── Summary row ── */}
      <button
        className={`${s.summary} ${panelOpen ? s.summaryOpen : ''}`}
        onClick={() => setPanelOpen(o => !o)}
      >
        <span className={s.summChev}>{panelOpen ? '▾' : '▸'}</span>
        {streaming && <span className={s.pulse} />}
        <span className={s.summText}>
          {groups.length} tool call{groups.length !== 1 ? 's' : ''}
        </span>
        <span className={s.summHint}>{panelOpen ? 'collapse' : 'expand'}</span>
      </button>

      {/* ── Tool groups ── */}
      {panelOpen && groups.map(g => {
        const name = extractName(g.call.text)
        const meta = toolMeta(name)
        const args = formatArgs(g.call.text)
        const open = isOpen(g.id)

        return (
          <div key={g.id} className={`${s.group} ${open ? s.groupOpen : ''}`}>

            {/* Group header */}
            <button className={s.groupHead} onClick={() => toggleGroup(g.id)}>
              <span className={s.gIcon}>{meta.icon}</span>
              <span className={s.gName}>{meta.label}</span>
              <span className={s.gSpacer} />
              <span className={s.gStatus}>
                {g.live
                  ? <span className={s.spinner} />
                  : g.result
                    ? <span className={s.done}>✓</span>
                    : null}
              </span>
              <span className={s.gChev}>{open ? '▾' : '▸'}</span>
            </button>

            {/* Group body */}
            {open && (
              <div className={s.groupBody}>
                {/* Args */}
                {args && (
                  <div className={s.argsBlock}>
                    <span className={s.argsLabel}>ARGS</span>
                    <pre className={s.argsPre}>{args}</pre>
                  </div>
                )}

                {/* Rendered result */}
                {g.result && (
                  <div
                    className={s.resultBlock}
                    dangerouslySetInnerHTML={{ __html: safeMarkdown(g.result.text) }}
                  />
                )}

                {/* Live fetching indicator */}
                {g.live && (
                  <div className={s.liveRow}>
                    <span className={s.liveDot} />
                    <span className={s.liveDot} />
                    <span className={s.liveDot} />
                    <span className={s.liveText}>fetching…</span>
                  </div>
                )}
              </div>
            )}
          </div>
        )
      })}
    </div>
  )
}
