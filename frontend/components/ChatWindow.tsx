'use client'

import { useEffect, useRef, useState } from 'react'
import type { Message as MsgType } from '@/lib/types'
import Message from './Message'
import s from './ChatWindow.module.css'

type Props = {
  messages: MsgType[]
  busy: boolean
  onChipClick?: (text: string) => void
  onConfirm?: (approved: boolean) => void
  onFeedback?: (msgId: string, feedback: 'up' | 'down') => void
  onSuggestionClick?: (text: string) => void
}

export default function ChatWindow({ messages, busy, onChipClick, onConfirm, onFeedback, onSuggestionClick }: Props) {
  const bottomRef = useRef<HTMLDivElement>(null)
  const wrapRef = useRef<HTMLDivElement>(null)
  const [showFab, setShowFab] = useState(false)

  // Auto-scroll: instant during streaming, smooth for discrete events
  const rafRef = useRef(0)
  const isStreaming = messages[messages.length - 1]?.streaming

  useEffect(() => {
    cancelAnimationFrame(rafRef.current)
    rafRef.current = requestAnimationFrame(() => {
      bottomRef.current?.scrollIntoView({ behavior: isStreaming ? 'instant' : 'smooth' })
    })
  }, [messages.length, messages[messages.length - 1]?.content, isStreaming])

  const handleScroll = () => {
    const el = wrapRef.current
    if (!el) return
    setShowFab(el.scrollHeight - el.scrollTop - el.clientHeight > 120)
  }

  if (messages.length === 0) {
    return (
      <div className={s.wrap}>
        <div className={s.empty}>
          <div className={s.emptyMark}>✦</div>
          <h2 className={s.emptyTitle}>How can I help you?</h2>
          <p className={s.emptyDesc}>
            Kafka · Web search · Gmail · Google Calendar · Persistent memory
          </p>
          <div className={s.chips}>
            {[
              'What are the latest AI news?',
              'Show my unread emails',
              'What meetings do I have this week?',
              'What is the weather in Islamabad?',
            ].map(t => (
              <button key={t} className={s.chip} onClick={() => onChipClick?.(t)}>
                {t}
              </button>
            ))}
          </div>
        </div>
      </div>
    )
  }

  return (
    <div className={s.wrap} ref={wrapRef} onScroll={handleScroll}>
      <div className={s.inner}>
        {messages.map(msg => (
          <Message key={msg.id} msg={msg} onConfirm={onConfirm} onFeedback={onFeedback} onSuggestionClick={onSuggestionClick} />
        ))}

        {busy && messages[messages.length - 1]?.role === 'user' && (
          <div className={s.thinking}>
            <span className={s.thinkMark}>✦</span>
            <span className={s.thinkDot} />
            <span className={s.thinkDot} />
            <span className={s.thinkDot} />
          </div>
        )}

        <div ref={bottomRef} />
      </div>

      <button
        className={`${s.fab} ${showFab ? s.fabVisible : ''}`}
        onClick={() => bottomRef.current?.scrollIntoView({ behavior: 'smooth' })}
        title="Scroll to bottom"
      >↓</button>
    </div>
  )
}
