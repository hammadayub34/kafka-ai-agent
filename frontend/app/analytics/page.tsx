'use client'

import { useEffect, useState } from 'react'
import Link from 'next/link'
import { useAuth } from '@/lib/auth'
import s from './analytics.module.css'

type Analytics = {
  tool_usage: Record<string, number>
  avg_response_ms: number
  error_count: number
  robustness_triggers: Record<string, number>
  total_chats: number
  total_tool_calls: number
  recent_errors: Array<{ event?: string; level?: string; data?: Record<string, unknown>; ts?: string }>
}

export default function AnalyticsPage() {
  const { authFetch } = useAuth()
  const [data, setData] = useState<Analytics | null>(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    authFetch('/api/analytics')
      .then(r => {
        if (!r.ok) throw new Error(`HTTP ${r.status}`)
        return r.json()
      })
      .then(setData)
      .catch(e => setError(e.message))
      .finally(() => setLoading(false))
  }, [authFetch])

  if (loading) return <div className={s.page}><div className={s.inner}><div className={s.loading}>Loading analytics…</div></div></div>
  if (error) return <div className={s.page}><div className={s.inner}><div className={s.error}>Error: {error}</div></div></div>
  if (!data) return null

  const sortedTools = Object.entries(data.tool_usage).sort((a, b) => b[1] - a[1])
  const maxToolCount = sortedTools.length > 0 ? sortedTools[0][1] : 1
  const sortedRobustness = Object.entries(data.robustness_triggers).sort((a, b) => b[1] - a[1])

  return (
    <div className={s.page}>
    <div className={s.inner}>
      <header className={s.header}>
        <Link href="/" className={s.back}>← Back to chat</Link>
        <h1 className={s.title}>Analytics</h1>
        <span className={s.subtitle}>Last 1000 log entries</span>
      </header>

      {/* Summary cards */}
      <div className={s.cards}>
        <div className={s.card}>
          <div className={s.cardValue}>{data.total_chats}</div>
          <div className={s.cardLabel}>Total Chats</div>
        </div>
        <div className={s.card}>
          <div className={s.cardValue}>{data.total_tool_calls}</div>
          <div className={s.cardLabel}>Tool Calls</div>
        </div>
        <div className={s.card}>
          <div className={s.cardValue}>{data.avg_response_ms.toFixed(0)}ms</div>
          <div className={s.cardLabel}>Avg LLM Response</div>
        </div>
        <div className={s.card}>
          <div className={`${s.cardValue} ${data.error_count > 0 ? s.errorValue : ''}`}>
            {data.error_count}
          </div>
          <div className={s.cardLabel}>Errors</div>
        </div>
      </div>

      {/* Tool usage */}
      <section className={s.section}>
        <h2 className={s.sectionTitle}>Tool Usage</h2>
        {sortedTools.length === 0 ? (
          <div className={s.empty}>No tool calls recorded yet.</div>
        ) : (
          <div className={s.barChart}>
            {sortedTools.map(([name, count]) => (
              <div key={name} className={s.barRow}>
                <span className={s.barLabel}>{name}</span>
                <div className={s.barTrack}>
                  <div
                    className={s.barFill}
                    style={{ width: `${(count / maxToolCount) * 100}%` }}
                  />
                </div>
                <span className={s.barCount}>{count}</span>
              </div>
            ))}
          </div>
        )}
      </section>

      {/* Robustness triggers */}
      {sortedRobustness.length > 0 && (
        <section className={s.section}>
          <h2 className={s.sectionTitle}>Robustness Triggers</h2>
          <div className={s.table}>
            <div className={`${s.tableRow} ${s.tableHeader}`}>
              <span>Layer</span>
              <span>Count</span>
            </div>
            {sortedRobustness.map(([layer, count]) => (
              <div key={layer} className={s.tableRow}>
                <span className={s.layerName}>{layer}</span>
                <span className={s.layerCount}>{count}</span>
              </div>
            ))}
          </div>
        </section>
      )}

      {/* Recent errors */}
      {data.recent_errors.length > 0 && (
        <section className={s.section}>
          <h2 className={s.sectionTitle}>Recent Errors</h2>
          <div className={s.errorList}>
            {data.recent_errors.map((err, i) => (
              <div key={i} className={s.errorEntry}>
                <span className={s.errorEvent}>{err.event ?? 'unknown'}</span>
                {err.ts && <span className={s.errorTime}>{new Date(err.ts).toLocaleString()}</span>}
                {err.data && (
                  <pre className={s.errorData}>{JSON.stringify(err.data, null, 2)}</pre>
                )}
              </div>
            ))}
          </div>
        </section>
      )}
    </div>
    </div>
  )
}
