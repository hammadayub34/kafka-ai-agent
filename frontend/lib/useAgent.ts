'use client'

import { useRef, useState } from 'react'
import type { AgentCallbacks } from './types'
import { getToken } from './auth'

export function useAgent() {
  const [busy, setBusy] = useState(false)
  const abortRef = useRef<AbortController | null>(null)

  const send = async (message: string, callbacks: AgentCallbacks, file?: File) => {
    setBusy(true)
    abortRef.current = new AbortController()

    let errored = false
    try {
      const body = new FormData()
      body.append('message', message)
      if (file) body.append('file', file)

      const headers: Record<string, string> = {}
      const token = getToken()
      if (token) headers['Authorization'] = `Bearer ${token}`

      const resp = await fetch('/api/chat/stream', {
        method: 'POST',
        headers,
        body,
        signal: abortRef.current.signal,
      })

      if (!resp.ok || !resp.body) {
        if (resp.status === 429) {
          try {
            const data = await resp.json()
            const detail = data.detail
            if (typeof detail === 'object' && detail.type === 'limit_reached') {
              throw new Error(detail.message || 'Daily limit reached. Upgrade to Pro for unlimited access.')
            }
          } catch (parseErr) {
            if (parseErr instanceof Error && parseErr.message.includes('limit')) throw parseErr
          }
          throw new Error('Rate limit exceeded. Please try again shortly.')
        }
        throw new Error(`Server error ${resp.status}`)
      }

      const reader = resp.body.getReader()
      const decoder = new TextDecoder()
      let buf = ''

      while (true) {
        const { done, value } = await reader.read()
        if (done) break

        buf += decoder.decode(value, { stream: true })
        const lines = buf.split('\n')
        buf = lines.pop() ?? ''

        for (const line of lines) {
          if (!line.startsWith('data: ')) continue
          const raw = line.slice(6).trim()
          if (raw === '[DONE]') { buf = ''; break }
          try {
            const evt = JSON.parse(raw) as { type: string; content: string }
            switch (evt.type) {
              case 'token':       callbacks.onToken(evt.content);      break
              case 'tool_call':   callbacks.onToolCall(evt.content);   break
              case 'tool_result': callbacks.onToolResult(evt.content); break
              case 'info':        callbacks.onInfo(evt.content);       break
              case 'error':       callbacks.onError(evt.content);      break
              case 'confirm':     callbacks.onConfirm(evt.content);    break
            }
          } catch { /* malformed event */ }
        }
      }
    } catch (e: unknown) {
      if (e instanceof Error && e.name !== 'AbortError') {
        errored = true
        callbacks.onError(e.message)
      }
    } finally {
      setBusy(false)
      if (!errored) callbacks.onDone()
    }
  }

  const stop = () => abortRef.current?.abort()

  return { send, stop, busy }
}
