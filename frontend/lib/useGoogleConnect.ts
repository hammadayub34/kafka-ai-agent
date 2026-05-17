'use client'

import { useCallback, useEffect, useRef, useState } from 'react'
import { useAuth } from './auth'

type Status = 'idle' | 'preparing' | 'awaiting' | 'connected' | 'error'

type Options = {
  /** Called with a friendly notification on success/info/error. */
  onNotify?: (message: string, kind: 'success' | 'info' | 'error') => void
  /** If set, treat free-plan users specially (e.g. push them to /plans). */
  onFreePlan?: () => void
}

type ConnectState = {
  status:   Status
  /** Authorization URL — exposed so the UI can show a clickable link when the popup is blocked. */
  url:      string | null
  /** True when the popup couldn't be opened (browser blocked it). */
  popupBlocked: boolean
}

/**
 * Centralised Google-connect flow used by /settings and the main chat header.
 *
 * Behaviour:
 *   · GET /api/auth/google/url to mint a fresh server-side state.
 *   · Try to open a popup with the URL.
 *   · If the popup is blocked, the URL is exposed via `state.url` so the UI
 *     can render a clickable fallback link the user can open manually.
 *   · Listen for postMessage('google-connected') from the callback page AND
 *     poll /status every 3s as a fallback (some browsers strip postMessage
 *     when the opener is cross-origin).
 *   · Auto-clean listeners + intervals on success, on hook unmount, or after
 *     a 5-minute window.
 */
export function useGoogleConnect(opts: Options = {}) {
  const { user, authFetch, refreshUser } = useAuth()
  const [state, setState] = useState<ConnectState>({
    status:       'idle',
    url:          null,
    popupBlocked: false,
  })

  // Refs so we can clean up across re-renders and the cleanup effect.
  const pollRef    = useRef<ReturnType<typeof setInterval> | null>(null)
  const timeoutRef = useRef<ReturnType<typeof setTimeout>  | null>(null)
  const listenerRef = useRef<((e: MessageEvent) => void)    | null>(null)

  const notify = useCallback(
    (msg: string, kind: 'success' | 'info' | 'error') => opts.onNotify?.(msg, kind),
    [opts],
  )

  const cleanup = useCallback(() => {
    if (pollRef.current)    { clearInterval(pollRef.current);  pollRef.current  = null }
    if (timeoutRef.current) { clearTimeout(timeoutRef.current); timeoutRef.current = null }
    if (listenerRef.current) {
      window.removeEventListener('message', listenerRef.current)
      listenerRef.current = null
    }
  }, [])

  // Make sure we don't leak intervals if the consumer unmounts mid-flow.
  useEffect(() => cleanup, [cleanup])

  const reset = useCallback(() => {
    cleanup()
    setState({ status: 'idle', url: null, popupBlocked: false })
  }, [cleanup])

  const finishSuccess = useCallback(async () => {
    cleanup()
    await refreshUser()
    setState({ status: 'connected', url: null, popupBlocked: false })
    notify('Google account connected', 'success')
  }, [cleanup, notify, refreshUser])

  const start = useCallback(async () => {
    // Free-plan guard — let the caller decide what to do.
    if (user?.plan === 'free') {
      opts.onFreePlan?.()
      notify('Google services require the Pro plan.', 'info')
      return
    }

    cleanup()
    setState({ status: 'preparing', url: null, popupBlocked: false })

    let url: string
    try {
      const r = await authFetch('/api/auth/google/url')
      if (!r.ok) throw new Error(`Server returned ${r.status}`)
      const data = await r.json()
      url = data.url
    } catch (e) {
      setState({ status: 'error', url: null, popupBlocked: false })
      notify(`Failed to start Google connect: ${e instanceof Error ? e.message : e}`, 'error')
      return
    }

    // Try the popup. If it returns null (blocked), surface the URL so the UI
    // can show "Open Google authorization →".
    const popup = window.open(url, '_blank', 'width=500,height=700,scrollbars=yes')
    const popupBlocked = !popup

    setState({ status: 'awaiting', url, popupBlocked })
    if (popupBlocked) {
      notify('Popup blocked — click the link to continue.', 'info')
    }

    // postMessage from the callback page is the fast path.
    const onMessage = (event: MessageEvent) => {
      if (event.data?.type === 'google-connected') {
        finishSuccess()
      } else if (event.data?.type === 'google-connect-failed') {
        cleanup()
        setState({ status: 'error', url, popupBlocked })
        notify('Google authorization failed. Please try again.', 'error')
      }
    }
    listenerRef.current = onMessage
    window.addEventListener('message', onMessage)

    // Polling fallback — postMessage can fail if opener is cross-origin or the
    // user copied the link into another browser entirely.
    pollRef.current = setInterval(async () => {
      try {
        const sr = await authFetch('/api/auth/google/status')
        if (!sr.ok) return
        const data = await sr.json()
        if (data.connected) finishSuccess()
      } catch { /* ignore */ }
    }, 3000)

    // Stop waiting after 5 minutes — Google's auth code is only good that long anyway.
    timeoutRef.current = setTimeout(() => {
      cleanup()
      setState(s => s.status === 'awaiting' ? { ...s, status: 'idle' } : s)
    }, 300_000)
  }, [authFetch, cleanup, finishSuccess, notify, opts, user?.plan])

  return { ...state, start, reset }
}
