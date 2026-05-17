'use client'

import { useState, useEffect, useCallback } from 'react'
import { useRouter } from 'next/navigation'
import Link from 'next/link'
import { useAuth } from '@/lib/auth'
import { useGoogleConnect } from '@/lib/useGoogleConnect'
import { useToast } from '@/lib/useToast'
import ToastContainer from '@/components/Toast'
import s from './settings.module.css'

const TIMEZONES = [
  'Asia/Karachi', 'Asia/Kolkata', 'Asia/Dubai', 'Asia/Shanghai', 'Asia/Tokyo',
  'Asia/Singapore', 'Asia/Jakarta', 'Asia/Seoul', 'Asia/Bangkok',
  'Europe/London', 'Europe/Paris', 'Europe/Berlin', 'Europe/Moscow',
  'Europe/Istanbul', 'Europe/Rome', 'Europe/Madrid',
  'America/New_York', 'America/Chicago', 'America/Denver', 'America/Los_Angeles',
  'America/Toronto', 'America/Sao_Paulo', 'America/Mexico_City',
  'Pacific/Auckland', 'Australia/Sydney', 'Australia/Melbourne',
  'Africa/Cairo', 'Africa/Lagos', 'Africa/Johannesburg',
  'US/Eastern', 'US/Central', 'US/Mountain', 'US/Pacific',
]

type Usage = {
  plan: string
  messages_used: number
  messages_limit: number | null
  tools_used: number
  tools_limit: number | null
}

export default function SettingsPage() {
  const router = useRouter()
  const { user, authFetch, refreshUser, logout } = useAuth()

  // Profile form state
  const [name, setName] = useState('')
  const [timezone, setTimezone] = useState('')
  const [briefingEmail, setBriefingEmail] = useState('')
  const [profileSaving, setProfileSaving] = useState(false)

  // Briefing form state
  const [briefingEnabled, setBriefingEnabled] = useState(false)
  const [briefingTime, setBriefingTime] = useState('06:00')
  const [briefingSaving, setBriefingSaving] = useState(false)

  // Password form
  const [currentPw, setCurrentPw] = useState('')
  const [newPw, setNewPw] = useState('')
  const [confirmPw, setConfirmPw] = useState('')
  const [pwSaving, setPwSaving] = useState(false)

  // Usage
  const [usage, setUsage] = useState<Usage | null>(null)

  // Google
  const [disconnecting, setDisconnecting] = useState(false)

  // Delete account
  const [deleteConfirm, setDeleteConfirm] = useState(false)
  const [deleting, setDeleting] = useState(false)

  // Toast
  const { toasts, show: toast, dismiss } = useToast()

  // Initialize form from user
  useEffect(() => {
    if (user) {
      setName(user.name)
      setTimezone(user.timezone)
      setBriefingEmail(user.briefing_email || '')
      setBriefingEnabled(user.briefing_enabled)
      setBriefingTime(user.briefing_time || '06:00')
    }
  }, [user])

  // Fetch usage
  const loadUsage = useCallback(async () => {
    try {
      const r = await authFetch('/api/auth/usage')
      if (r.ok) setUsage(await r.json())
    } catch { /* ignore */ }
  }, [authFetch])

  useEffect(() => { loadUsage() }, [loadUsage])

  const showMsg = (text: string, type: 'success' | 'error' | 'info') => toast(text, type)

  // Save profile
  const saveProfile = async () => {
    if (profileSaving) return
    setProfileSaving(true)
    try {
      const body: Record<string, string> = {}
      if (name !== user?.name) body.name = name
      if (timezone !== user?.timezone) body.timezone = timezone
      if (Object.keys(body).length === 0) {
        showMsg('No changes to save', 'error')
        return
      }
      const r = await authFetch('/api/auth/profile', {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      })
      if (!r.ok) {
        const d = await r.json().catch(() => ({}))
        throw new Error(d.detail || 'Failed to save')
      }
      await refreshUser()
      showMsg('Profile updated', 'success')
    } catch (e: unknown) {
      showMsg(e instanceof Error ? e.message : 'Failed to save', 'error')
    } finally {
      setProfileSaving(false)
    }
  }

  // Change password
  const changePassword = async () => {
    if (pwSaving) return
    if (newPw !== confirmPw) { showMsg('Passwords do not match', 'error'); return }
    if (newPw.length < 8) { showMsg('Password must be at least 8 characters', 'error'); return }
    setPwSaving(true)
    try {
      const r = await authFetch('/api/auth/password', {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ current_password: currentPw, new_password: newPw }),
      })
      if (!r.ok) {
        const d = await r.json().catch(() => ({}))
        throw new Error(d.detail || 'Failed to change password')
      }
      setCurrentPw('')
      setNewPw('')
      setConfirmPw('')
      showMsg('Password changed successfully', 'success')
    } catch (e: unknown) {
      showMsg(e instanceof Error ? e.message : 'Failed', 'error')
    } finally {
      setPwSaving(false)
    }
  }

  // Save briefing settings
  const saveBriefing = async () => {
    if (briefingSaving) return
    if (briefingEnabled && !briefingEmail.trim()) {
      showMsg('Enter an email address for briefings', 'error')
      return
    }
    setBriefingSaving(true)
    try {
      const r = await authFetch('/api/auth/profile', {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          briefing_email: briefingEmail,
          briefing_enabled: briefingEnabled,
          briefing_time: briefingTime,
        }),
      })
      if (!r.ok) {
        const d = await r.json().catch(() => ({}))
        throw new Error(d.detail || 'Failed to save')
      }
      await refreshUser()
      showMsg(briefingEnabled ? `Daily briefing scheduled at ${briefingTime}` : 'Daily briefing disabled', 'success')
    } catch (e: unknown) {
      showMsg(e instanceof Error ? e.message : 'Failed', 'error')
    } finally {
      setBriefingSaving(false)
    }
  }

  // Google connect — uses the shared hook so we get the popup-blocked
  // fallback link, postMessage + polling for free, and consistent UX.
  const google = useGoogleConnect({
    onNotify:   showMsg,
    onFreePlan: () => router.push('/plans'),
  })
  const connectGoogle = google.start

  // Google disconnect
  const disconnectGoogle = async () => {
    setDisconnecting(true)
    try {
      const r = await authFetch('/api/auth/google/disconnect', { method: 'DELETE' })
      if (!r.ok) throw new Error('Failed')
      await refreshUser()
      showMsg('Google account disconnected', 'success')
    } catch {
      showMsg('Failed to disconnect', 'error')
    } finally {
      setDisconnecting(false)
    }
  }

  // Delete account
  const deleteAccount = async () => {
    if (!deleteConfirm) { setDeleteConfirm(true); return }
    setDeleting(true)
    try {
      const r = await authFetch('/api/auth/account', { method: 'DELETE' })
      if (!r.ok) throw new Error('Failed')
      logout()
    } catch {
      showMsg('Failed to delete account', 'error')
      setDeleting(false)
      setDeleteConfirm(false)
    }
  }

  // Clear memory
  const [clearing, setClearing] = useState(false)
  const clearMemory = async () => {
    if (clearing) return
    setClearing(true)
    try {
      const r = await authFetch('/api/memory', { method: 'DELETE' })
      if (!r.ok) throw new Error('Failed')
      showMsg('Memory and conversations cleared', 'success')
      // Hard reload so useConversations remounts with empty DB
      setTimeout(() => { window.location.href = '/' }, 1200)
    } catch {
      showMsg('Failed to clear memory', 'error')
    } finally {
      setClearing(false)
    }
  }

  if (!user) return null

  const memberDate = user.created_at
    ? new Date(user.created_at).toLocaleDateString('en-US', { year: 'numeric', month: 'long', day: 'numeric' })
    : null

  return (
    <div className={s.container}>
      <div className={s.inner}>
        <Link href="/" className={s.back}>&larr; Back to chat</Link>
        <h1 className={s.title}>Settings</h1>
        <p className={s.subtitle}>{user.email}</p>

        {/* ── Account ── */}
        <div className={s.section}>
          <div className={s.sectionHeader}>
            <h2 className={s.sectionTitle}>Account</h2>
          </div>
          <div className={s.sectionBody}>
            <div className={s.field}>
              <span className={s.fieldLabel}>Email</span>
              <span className={s.fieldValue}>{user.email}</span>
            </div>
            <div className={s.editRow}>
              <label className={s.editLabel}>Name</label>
              <input
                className={s.editInput}
                value={name}
                onChange={e => setName(e.target.value)}
                placeholder="Your name"
              />
            </div>
            <div className={s.editRow}>
              <label className={s.editLabel}>Timezone</label>
              <select
                className={s.editSelect}
                value={timezone}
                onChange={e => setTimezone(e.target.value)}
              >
                {TIMEZONES.map(tz => <option key={tz} value={tz}>{tz}</option>)}
                {!TIMEZONES.includes(timezone) && <option value={timezone}>{timezone}</option>}
              </select>
            </div>
            <div className={s.actions}>
              <button className={`${s.btn} ${s.btnPrimary}`} onClick={saveProfile} disabled={profileSaving}>
                {profileSaving ? 'Saving...' : 'Save changes'}
              </button>
            </div>
          </div>
        </div>

        {/* ── Security ── */}
        <div className={s.section}>
          <div className={s.sectionHeader}>
            <h2 className={s.sectionTitle}>Security</h2>
          </div>
          <div className={s.sectionBody}>
            <div className={s.editRow}>
              <label className={s.editLabel}>Current</label>
              <input
                className={s.editInput}
                type="password"
                value={currentPw}
                onChange={e => setCurrentPw(e.target.value)}
                placeholder="Current password"
              />
            </div>
            <div className={s.editRow}>
              <label className={s.editLabel}>New</label>
              <input
                className={s.editInput}
                type="password"
                value={newPw}
                onChange={e => setNewPw(e.target.value)}
                placeholder="New password (min 8 chars)"
              />
            </div>
            <div className={s.editRow}>
              <label className={s.editLabel}>Confirm</label>
              <input
                className={s.editInput}
                type="password"
                value={confirmPw}
                onChange={e => setConfirmPw(e.target.value)}
                placeholder="Confirm new password"
              />
            </div>
            <div className={s.actions}>
              <button
                className={`${s.btn} ${s.btnSecondary}`}
                onClick={changePassword}
                disabled={pwSaving || !currentPw || !newPw}
              >
                {pwSaving ? 'Changing...' : 'Change password'}
              </button>
            </div>
          </div>
        </div>

        {/* ── Plan & Usage ── */}
        <div className={s.section}>
          <div className={s.sectionHeader}>
            <h2 className={s.sectionTitle}>Plan & Usage</h2>
            <span className={`${s.sectionBadge} ${user.plan === 'pro' ? s.badgePro : s.badgeFree}`}>
              {user.plan}
            </span>
          </div>
          <div className={s.sectionBody}>
            {usage && usage.plan === 'free' && usage.messages_limit && (
              <>
                <div className={s.usageRow}>
                  <div className={s.usageHeader}>
                    <span className={s.usageLabel}>Messages today</span>
                    <span className={s.usageCount}>{usage.messages_used} / {usage.messages_limit}</span>
                  </div>
                  <div className={s.usageTrack}>
                    <div
                      className={`${s.usageFill} ${(usage.messages_used / usage.messages_limit) > 0.8 ? s.usageFillHigh : ''}`}
                      style={{ width: `${Math.min(100, (usage.messages_used / usage.messages_limit) * 100)}%` }}
                    />
                  </div>
                </div>
                <div className={s.usageRow}>
                  <div className={s.usageHeader}>
                    <span className={s.usageLabel}>Tool calls today</span>
                    <span className={s.usageCount}>{usage.tools_used} / {usage.tools_limit}</span>
                  </div>
                  <div className={s.usageTrack}>
                    <div
                      className={`${s.usageFill} ${usage.tools_limit && (usage.tools_used / usage.tools_limit) > 0.8 ? s.usageFillHigh : ''}`}
                      style={{ width: `${Math.min(100, usage.tools_limit ? (usage.tools_used / usage.tools_limit) * 100 : 0)}%` }}
                    />
                  </div>
                </div>
              </>
            )}
            {usage && usage.plan === 'pro' && (
              <div className={s.usageUnlimited}>
                Unlimited messages and tool calls
              </div>
            )}
            <div className={s.actions}>
              <Link href="/plans" className={`${s.btn} ${user.plan === 'free' ? s.btnPrimary : s.btnSecondary}`}>
                {user.plan === 'free' ? 'Upgrade to Pro' : 'Manage plan'}
              </Link>
            </div>
          </div>
        </div>

        {/* ── Google ── */}
        <div className={s.section}>
          <div className={s.sectionHeader}>
            <h2 className={s.sectionTitle}>Google Services</h2>
          </div>
          <div className={s.sectionBody}>
            <div className={s.googleRow}>
              <div className={s.googleStatus}>
                <span className={`${s.googleDot} ${user.google_connected ? s.dotConnected : s.dotDisconnected}`} />
                <span className={s.googleLabel}>
                  {user.google_connected ? 'Connected' : 'Not connected'}
                </span>
              </div>
              {user.google_connected ? (
                <button
                  className={`${s.btn} ${s.btnDanger} ${s.btnSmall}`}
                  onClick={disconnectGoogle}
                  disabled={disconnecting}
                >
                  {disconnecting ? 'Disconnecting...' : 'Disconnect'}
                </button>
              ) : (
                <button
                  className={`${s.btn} ${s.btnPrimary} ${s.btnSmall}`}
                  onClick={connectGoogle}
                  disabled={google.status === 'preparing' || google.status === 'awaiting'}
                >
                  {user.plan === 'free'
                    ? 'Upgrade to connect'
                    : google.status === 'awaiting'
                      ? 'Waiting for Google…'
                      : google.status === 'preparing'
                        ? 'Preparing…'
                        : 'Connect Google'}
                </button>
              )}
            </div>

            {/* Fallback link — always shown while waiting, so users whose
                browser blocked the popup can still finish the flow. */}
            {!user.google_connected && google.url && google.status === 'awaiting' && (
              <div
                style={{
                  marginTop: 12,
                  padding: '10px 12px',
                  border: '1px solid var(--border)',
                  borderRadius: 8,
                  background: 'var(--bg)',
                  fontFamily: 'var(--font-mono)',
                  fontSize: 12,
                  lineHeight: 1.5,
                  color: 'var(--text-2)',
                }}
              >
                {google.popupBlocked
                  ? 'Your browser blocked the popup. '
                  : 'Didn’t see the popup? '}
                <a
                  href={google.url}
                  target="_blank"
                  rel="noopener noreferrer"
                  style={{ color: 'var(--amber)', textDecoration: 'underline' }}
                >
                  Open Google authorization →
                </a>
                <br />
                You can also copy this link to finish the flow on another device — it’s single-use and expires in 10 minutes.
              </div>
            )}

            {!user.google_connected && (
              <p style={{ fontFamily: 'var(--font-mono)', fontSize: '11px', color: 'var(--text-3)', margin: '4px 0 0', lineHeight: 1.5 }}>
                {user.plan === 'free'
                  ? 'Google services (Gmail, Calendar, Drive, Tasks, Contacts) require the Pro plan.'
                  : 'Connect to access Gmail, Calendar, Drive, Tasks, and Contacts.'}
              </p>
            )}
          </div>
        </div>

        {/* ── Daily Briefing ── */}
        <div className={s.section}>
          <div className={s.sectionHeader}>
            <h2 className={s.sectionTitle}>Daily Briefing</h2>
            {user.plan !== 'pro' && (
              <span className={`${s.sectionBadge} ${s.badgeFree}`}>Pro only</span>
            )}
          </div>
          {user.plan !== 'pro' ? (
            <div className={s.sectionBody}>
              <p style={{ fontFamily: 'var(--font-mono)', fontSize: '12px', color: 'var(--text-3)', lineHeight: 1.6, margin: 0 }}>
                Get a daily morning briefing email with weather, emails, calendar, tasks, and news.
              </p>
              <div className={s.actions}>
                <Link href="/plans" className={`${s.btn} ${s.btnPrimary}`}>Upgrade to Pro</Link>
              </div>
            </div>
          ) : (
            <div className={s.sectionBody}>
              <div className={s.editRow}>
                <label className={s.editLabel}>Email</label>
                <input
                  className={s.editInput}
                  value={briefingEmail}
                  onChange={e => setBriefingEmail(e.target.value)}
                  placeholder="Email to receive briefings"
                  type="email"
                />
              </div>
              <div className={s.editRow}>
                <label className={s.editLabel}>Time</label>
                <select
                  className={s.editSelect}
                  value={briefingTime}
                  onChange={e => setBriefingTime(e.target.value)}
                >
                  {Array.from({ length: 24 }, (_, h) => {
                    const val = `${String(h).padStart(2, '0')}:00`
                    const label = h === 0 ? '12:00 AM' : h < 12 ? `${h}:00 AM` : h === 12 ? '12:00 PM' : `${h - 12}:00 PM`
                    return <option key={val} value={val}>{label}</option>
                  })}
                </select>
              </div>
              <div className={s.checkRow}>
                <label className={s.checkLabel}>
                  <input
                    type="checkbox"
                    checked={briefingEnabled}
                    onChange={e => setBriefingEnabled(e.target.checked)}
                    className={s.checkbox}
                  />
                  <span>Send daily briefing email</span>
                </label>
              </div>
              <div className={s.actions}>
                <button className={`${s.btn} ${s.btnPrimary}`} onClick={saveBriefing} disabled={briefingSaving}>
                  {briefingSaving ? 'Saving...' : 'Save briefing settings'}
                </button>
              </div>
            </div>
          )}
        </div>

        {/* ── Danger Zone ── */}
        <div className={s.section} style={{ borderColor: 'rgba(192, 90, 90, 0.2)' }}>
          <div className={s.sectionHeader} style={{ borderColor: 'rgba(192, 90, 90, 0.15)' }}>
            <h2 className={s.sectionTitle} style={{ color: 'var(--red)' }}>Danger Zone</h2>
          </div>
          <div className={s.dangerBody}>
            <div className={s.dangerItem}>
              <span className={s.dangerText}>Clear all memory and conversation history</span>
              <button className={`${s.btn} ${s.btnDanger} ${s.btnSmall}`} onClick={clearMemory} disabled={clearing}>
                {clearing ? 'Clearing...' : 'Clear memory'}
              </button>
            </div>
            <div className={s.dangerItem}>
              <span className={s.dangerText}>Permanently delete your account and all data</span>
              <button
                className={`${s.btn} ${s.btnDanger} ${s.btnSmall}`}
                onClick={deleteAccount}
                disabled={deleting}
              >
                {deleting ? 'Deleting...' : deleteConfirm ? 'Confirm delete' : 'Delete account'}
              </button>
            </div>
            {deleteConfirm && !deleting && (
              <p style={{ fontFamily: 'var(--font-mono)', fontSize: '11px', color: 'var(--red)', margin: 0 }}>
                This action is irreversible. Click again to confirm.
              </p>
            )}
          </div>
        </div>

        {memberDate && (
          <p className={s.memberSince}>Member since {memberDate}</p>
        )}
      </div>
      <ToastContainer toasts={toasts} onDismiss={dismiss} />
    </div>
  )
}
