'use client'

import { Component, type ReactNode } from 'react'

type Props = { children: ReactNode }
type State = { hasError: boolean; error: string }

export default class ErrorBoundary extends Component<Props, State> {
  state: State = { hasError: false, error: '' }

  static getDerivedStateFromError(err: Error) {
    return { hasError: true, error: err.message }
  }

  render() {
    if (!this.state.hasError) return this.props.children

    return (
      <div style={{
        display: 'flex', flexDirection: 'column', alignItems: 'center',
        justifyContent: 'center', height: '100%', gap: 16,
        fontFamily: 'var(--font-mono)', color: 'var(--text-2)',
      }}>
        <span style={{ fontSize: 36 }}>&#x26A0;</span>
        <p style={{ fontSize: 14 }}>Something went wrong.</p>
        <p style={{ fontSize: 12, color: 'var(--text-3)', maxWidth: 400, textAlign: 'center' }}>
          {this.state.error}
        </p>
        <button
          onClick={() => this.setState({ hasError: false, error: '' })}
          style={{
            padding: '8px 20px', borderRadius: 6, border: '1px solid var(--border-bright)',
            background: 'var(--surface)', color: 'var(--text)', cursor: 'pointer',
            fontFamily: 'var(--font-mono)', fontSize: 13,
          }}
        >
          Try again
        </button>
      </div>
    )
  }
}
