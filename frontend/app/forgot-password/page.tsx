'use client'

import { useState, FormEvent, useRef, KeyboardEvent, ClipboardEvent } from 'react'
import { useRouter } from 'next/navigation'
import { useAuth } from '@/lib/auth'
import styles from '../login/auth.module.css'

type Step = 'request' | 'reset'

export default function ForgotPasswordPage() {
  const router = useRouter()
  const { forgotPassword, resetPassword } = useAuth()

  const [step, setStep] = useState<Step>('request')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [confirmPw, setConfirmPw] = useState('')
  const [info, setInfo] = useState('')
  const [devCode, setDevCode] = useState('')
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  const [resending, setResending] = useState(false)

  const [otp, setOtp] = useState(['', '', '', '', '', ''])
  const otpRefs = useRef<(HTMLInputElement | null)[]>([])

  function fillOtp(code: string) {
    const digits = code.replace(/\D/g, '').slice(0, 6).padEnd(6, '')
    setOtp(digits.split('').map(d => (d === ' ' ? '' : d)))
  }

  async function handleRequest(e: FormEvent) {
    e.preventDefault()
    setError('')
    setInfo('')
    setDevCode('')
    setLoading(true)
    try {
      const res = await forgotPassword(email)
      setInfo(res.message)
      if (res.dev_code) {
        setDevCode(res.dev_code)
        fillOtp(res.dev_code)
      }
      setStep('reset')
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Could not send reset code')
    } finally {
      setLoading(false)
    }
  }

  function handleOtpChange(index: number, value: string) {
    if (!/^\d*$/.test(value)) return
    const next = [...otp]
    next[index] = value.slice(-1)
    setOtp(next)
    if (value && index < 5) otpRefs.current[index + 1]?.focus()
  }

  function handleOtpKeyDown(index: number, e: KeyboardEvent) {
    if (e.key === 'Backspace' && !otp[index] && index > 0) {
      otpRefs.current[index - 1]?.focus()
    }
  }

  function handleOtpPaste(e: ClipboardEvent) {
    const text = e.clipboardData.getData('text').replace(/\D/g, '').slice(0, 6)
    if (!text) return
    e.preventDefault()
    const next = ['', '', '', '', '', '']
    for (let i = 0; i < text.length; i++) next[i] = text[i]
    setOtp(next)
    otpRefs.current[Math.min(text.length, 5)]?.focus()
  }

  async function handleReset(e: FormEvent) {
    e.preventDefault()
    setError('')
    const code = otp.join('')
    if (code.length !== 6) {
      setError('Enter the 6-digit code from your email.')
      return
    }
    if (password.length < 8) {
      setError('Password must be at least 8 characters.')
      return
    }
    if (password !== confirmPw) {
      setError('Passwords do not match.')
      return
    }
    setLoading(true)
    try {
      await resetPassword(email, code, password)
      // resetPassword signs the user in on this device — go straight in.
      router.push('/')
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Reset failed')
      // Clear OTP on bad code so the user can retype without backspacing.
      setOtp(['', '', '', '', '', ''])
      otpRefs.current[0]?.focus()
    } finally {
      setLoading(false)
    }
  }

  async function handleResend() {
    setResending(true)
    setError('')
    try {
      const res = await forgotPassword(email)
      setInfo(res.message)
      if (res.dev_code) {
        setDevCode(res.dev_code)
        fillOtp(res.dev_code)
      }
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Failed to resend')
    } finally {
      setResending(false)
    }
  }

  return (
    <div className={styles.container}>
      <div className={styles.card}>
        <div className={styles.logo}>&#10022; Kafka</div>

        {step === 'request' ? (
          <>
            <p className={styles.subtitle}>Reset your password</p>
            <p className={styles.stepInfo}>
              Enter the email tied to your account.<br />
              We&apos;ll send a 6-digit code.
            </p>

            <form onSubmit={handleRequest} className={styles.form} style={{ marginTop: 20 }} suppressHydrationWarning>
              <label className={styles.label}>
                Email
                <input
                  type="email"
                  value={email}
                  onChange={e => setEmail(e.target.value)}
                  className={styles.input}
                  placeholder="you@example.com"
                  required
                  autoFocus
                  suppressHydrationWarning
                />
              </label>

              {error && <p className={styles.error}>{error}</p>}

              <button type="submit" className={styles.button} disabled={loading} suppressHydrationWarning>
                {loading ? 'Sending...' : 'Send reset code'}
              </button>
            </form>

            <p className={styles.footer}>
              Remembered it?{' '}
              <a href="/login" className={styles.link}>Sign in</a>
            </p>
          </>
        ) : (
          <>
            <p className={styles.subtitle}>Choose a new password</p>
            <p className={styles.stepInfo}>
              We sent a 6-digit code to<br />
              <strong style={{ color: 'var(--amber)' }}>{email}</strong>
            </p>

            <form onSubmit={handleReset} className={styles.form} style={{ marginTop: 20 }} suppressHydrationWarning>
              <div className={styles.otpGroup} onPaste={handleOtpPaste}>
                {otp.map((digit, i) => (
                  <input
                    key={i}
                    ref={el => { otpRefs.current[i] = el }}
                    type="text"
                    inputMode="numeric"
                    maxLength={1}
                    value={digit}
                    onChange={e => handleOtpChange(i, e.target.value)}
                    onKeyDown={e => handleOtpKeyDown(i, e)}
                    className={styles.otpInput}
                    autoFocus={i === 0}
                    aria-label={`Reset code digit ${i + 1}`}
                    suppressHydrationWarning
                  />
                ))}
              </div>

              {devCode && (
                <p className={styles.success}>
                  Dev mode — email service is offline. Your code: <strong style={{ color: 'var(--amber)', letterSpacing: 2 }}>{devCode}</strong>
                </p>
              )}
              {!devCode && info && <p className={styles.success}>{info}</p>}

              <label className={styles.label}>
                New password
                <input
                  type="password"
                  value={password}
                  onChange={e => setPassword(e.target.value)}
                  className={styles.input}
                  placeholder="Min 8 characters"
                  required
                  minLength={8}
                  suppressHydrationWarning
                />
              </label>

              <label className={styles.label}>
                Confirm new password
                <input
                  type="password"
                  value={confirmPw}
                  onChange={e => setConfirmPw(e.target.value)}
                  className={styles.input}
                  placeholder="Confirm password"
                  required
                  suppressHydrationWarning
                />
              </label>

              {error && <p className={styles.error}>{error}</p>}

              <button type="submit" className={styles.button} disabled={loading} suppressHydrationWarning>
                {loading ? 'Resetting...' : 'Reset password'}
              </button>

              <button
                type="button"
                className={styles.resendBtn}
                onClick={handleResend}
                disabled={resending}
              >
                {resending ? 'Sending...' : 'Resend code'}
              </button>

              <button
                type="button"
                className={styles.resendBtn}
                onClick={() => {
                  setStep('request')
                  setOtp(['', '', '', '', '', ''])
                  setPassword('')
                  setConfirmPw('')
                  setError('')
                  setInfo('')
                  setDevCode('')
                }}
              >
                Use a different email
              </button>
            </form>
          </>
        )}
      </div>
    </div>
  )
}
