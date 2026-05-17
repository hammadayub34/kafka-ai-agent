'use client'

import { memo, useEffect, useRef, useState } from 'react'
import type { Message as MsgType } from '@/lib/types'
import { safeMarkdown } from '@/lib/safeMarkdown'
import ToolPanel from './ToolPanel'
import s from './Message.module.css'

type Props = {
  msg: MsgType
  onConfirm?: (approved: boolean) => void
  onFeedback?: (msgId: string, feedback: 'up' | 'down') => void
  onSuggestionClick?: (text: string) => void
}

export default memo(function Message({ msg, onConfirm, onFeedback, onSuggestionClick }: Props) {
  const bubbleRef = useRef<HTMLDivElement>(null)

  // Wire up copy buttons inside code blocks. Uses event delegation on the
  // bubble so the listener count is O(1) regardless of how many code blocks
  // the markdown rendered — and so cleanup is a single removeEventListener.
  useEffect(() => {
    const root = bubbleRef.current
    if (!root) return
    const onClick = async (e: Event) => {
      const target = e.target as HTMLElement | null
      const btn = target?.closest<HTMLButtonElement>('.code-copy-btn')
      if (!btn || !root.contains(btn)) return
      const code = btn.dataset.code ?? ''
      try {
        await navigator.clipboard.writeText(
          code.replace(/&amp;/g, '&').replace(/&lt;/g, '<').replace(/&gt;/g, '>')
        )
        btn.textContent = 'Copied!'
        btn.classList.add('copied')
        setTimeout(() => { btn.textContent = 'Copy'; btn.classList.remove('copied') }, 2000)
      } catch { /* clipboard denied */ }
    }
    root.addEventListener('click', onClick)
    return () => root.removeEventListener('click', onClick)
  }, [msg.content])

  const [copied, setCopied] = useState(false)

  const copy = async () => {
    if (!bubbleRef.current) return
    try {
      await navigator.clipboard.writeText(bubbleRef.current.innerText)
      setCopied(true)
      setTimeout(() => setCopied(false), 2000)
    } catch { /* denied */ }
  }

  const fmtTime = (iso: string) =>
    new Date(iso).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })

  if (msg.role === 'user') {
    return (
      <div className={`${s.wrap} ${s.userWrap}`}>
        <div className={s.userBubble}>
          {msg.attachment && (
            <div className={s.attachmentBadge}>
              {msg.attachment.kind === 'image' && msg.attachment.dataUrl
                ? <img src={msg.attachment.dataUrl} alt={msg.attachment.name} className={s.attachThumb} />
                : <span className={s.attachFileIcon}>📄</span>
              }
              <span className={s.attachName}>{msg.attachment.name}</span>
            </div>
          )}
          {msg.content.trim() && (
            <div
              className={s.userText}
              dangerouslySetInnerHTML={{ __html: safeMarkdown(msg.content) }}
            />
          )}
        </div>
        <span className={s.time}>{fmtTime(msg.time)}</span>
      </div>
    )
  }

  return (
    <div className={`${s.wrap} ${s.agentWrap}`}>
      <div className={s.agentHeader}>
        <span className={s.agentMark}>✦</span>
        <span className={s.agentLabel}>Kafka</span>
        <span className={s.time}>{fmtTime(msg.time)}</span>
      </div>

      {msg.toolRows.length > 0 && (
        <ToolPanel rows={msg.toolRows} streaming={msg.streaming} />
      )}

      <div className={s.agentBody}>
        <div
          ref={bubbleRef}
          className={`${s.agentText} ${msg.streaming ? s.streaming : ''}`}
          dangerouslySetInnerHTML={{
            __html: msg.content
              ? safeMarkdown(msg.content) + (msg.streaming ? '<span class="cursor">▋</span>' : '')
              : msg.streaming
                ? '<span class="cursor">▋</span>'
                : msg.toolRows.length > 0
                  ? '<span style="opacity:0.5">Done.</span>'
                  : ''
          }}
        />

        {msg.confirm && (
          <div className={s.confirmCard}>
            <div className={s.confirmHeader}>Confirm action</div>
            <code className={s.confirmAction}>{msg.confirm.action}</code>
            {msg.confirm.status === 'pending' ? (
              <div className={s.confirmBtns}>
                <button className={s.confirmApprove} onClick={() => onConfirm?.(true)}>Approve</button>
                <button className={s.confirmDeny} onClick={() => onConfirm?.(false)}>Cancel</button>
              </div>
            ) : (
              <div className={`${s.confirmStatus} ${msg.confirm.status === 'approved' ? s.statusApproved : s.statusDenied}`}>
                {msg.confirm.status === 'approved' ? 'Approved' : 'Cancelled'}
              </div>
            )}
          </div>
        )}

        {!msg.streaming && msg.content && (
          <div className={s.actions}>
            <button className={`${s.actBtn} ${copied ? s.copied : ''}`} onClick={copy}>
              {copied ? '✓ Copied' : '⎘ Copy'}
            </button>
            <button
              className={`${s.actBtn} ${msg.feedback === 'up' ? s.feedbackActive : ''}`}
              onClick={() => onFeedback?.(msg.id, 'up')}
              title="Good response"
            >
              👍
            </button>
            <button
              className={`${s.actBtn} ${msg.feedback === 'down' ? s.feedbackActive : ''}`}
              onClick={() => onFeedback?.(msg.id, 'down')}
              title="Poor response"
            >
              👎
            </button>
          </div>
        )}

        {!msg.streaming && msg.suggestions && msg.suggestions.length > 0 && (
          <div className={s.suggestions}>
            {msg.suggestions.map((sug, i) => (
              <button key={i} className={s.sugChip} onClick={() => onSuggestionClick?.(sug)}>
                {sug}
              </button>
            ))}
          </div>
        )}
      </div>
    </div>
  )
})
