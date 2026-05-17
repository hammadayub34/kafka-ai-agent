'use client'

import { useState, FormEvent, useRef, KeyboardEvent } from 'react'
import { useRouter } from 'next/navigation'
import { useAuth } from '@/lib/auth'
import styles from '../login/auth.module.css'

type Step = 'form' | 'verify'

export default function SignupPage() {
  const router = useRouter()
  const { signup, verify, resendCode } = useAuth()

  const [step, setStep] = useState<Step>('form')
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [confirmPw, setConfirmPw] = useState('')
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)

  // OTP
  const [otp, setOtp] = useState(['', '', '', '', '', ''])
  const otpRefs = useRef<(HTMLInputElement | null)[]>([])
  const [resending, setResending] = useState(false)

  async function handleSignup(e: FormEvent) {
    e.preventDefault()
    setError('')
    if (password !== confirmPw) {
      setError('Passwords do not match')
      return
    }
    if (password.length < 8) {
      setError('Password must be at least 8 characters')
      return
    }
    setLoading(true)
    try {
      const result = await signup(name, email, password)
      if (result.auto_verified) {
        // Email sending failed — account auto-verified with tokens
        router.push('/')
      } else {
        setStep('verify')
      }
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Signup failed')
    } finally {
      setLoading(false)
    }
  }

  function handleOtpChange(index: number, value: string) {
    if (!/^\d*$/.test(value)) return
    const next = [...otp]
    next[index] = value.slice(-1)
    setOtp(next)

    if (value && index < 5) {
      otpRefs.current[index + 1]?.focus()
    }

    // Auto-submit when all 6 digits entered
    if (next.every(d => d) && next.join('').length === 6) {
      handleVerify(next.join(''))
    }
  }

  function handleOtpKeyDown(index: number, e: KeyboardEvent) {
    if (e.key === 'Backspace' && !otp[index] && index > 0) {
      otpRefs.current[index - 1]?.focus()
    }
  }

  async function handleVerify(code?: string) {
    const finalCode = code || otp.join('')
    if (finalCode.length !== 6) {
      setError('Enter the 6-digit code from your email')
      return
    }
    setError('')
    setLoading(true)
    try {
      await verify(email, finalCode)
      router.push('/')
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Verification failed')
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
      await resendCode(email)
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

        {step === 'form' ? (
          <>
            <p className={styles.subtitle}>Create your account</p>
            <form onSubmit={handleSignup} className={styles.form}>
              <label className={styles.label}>
                Name
                <input
                  type="text"
                  value={name}
                  onChange={e => setName(e.target.value)}
                  className={styles.input}
                  placeholder="Your name"
                  required
                  autoFocus
                />
              </label>
              <label className={styles.label}>
                Email
                <input
                  type="email"
                  value={email}
                  onChange={e => setEmail(e.target.value)}
                  className={styles.input}
                  placeholder="you@example.com"
                  required
                />
              </label>
              <label className={styles.label}>
                Password
                <input
                  type="password"
                  value={password}
                  onChange={e => setPassword(e.target.value)}
                  className={styles.input}
                  placeholder="Min 8 characters"
                  required
                  minLength={8}
                />
              </label>
              <label className={styles.label}>
                Confirm Password
                <input
                  type="password"
                  value={confirmPw}
                  onChange={e => setConfirmPw(e.target.value)}
                  className={styles.input}
                  placeholder="Confirm password"
                  required
                />
              </label>

              {error && <p className={styles.error}>{error}</p>}

              <button type="submit" className={styles.button} disabled={loading}>
                {loading ? 'Creating account...' : 'Create Account'}
              </button>
            </form>
            <p className={styles.footer}>
              Already have an account?{' '}
              <a href="/login" className={styles.link}>Sign in</a>
            </p>
          </>
        ) : (
          <>
            <p className={styles.subtitle}>Verify your email</p>
            <p className={styles.stepInfo}>
              We sent a 6-digit code to<br />
              <strong style={{ color: 'var(--amber)' }}>{email}</strong>
            </p>

            <div className={styles.form} style={{ marginTop: 20 }}>
              <div className={styles.otpGroup}>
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
                  />
                ))}
              </div>

              {error && <p className={styles.error}>{error}</p>}

              <button
                type="button"
                className={styles.button}
                disabled={loading || otp.join('').length < 6}
                onClick={() => handleVerify()}
              >
                {loading ? 'Verifying...' : 'Verify Email'}
              </button>

              <button
                type="button"
                className={styles.resendBtn}
                onClick={handleResend}
                disabled={resending}
              >
                {resending ? 'Sending...' : 'Resend code'}
              </button>
            </div>
          </>
        )}
      </div>
    </div>
  )
}
