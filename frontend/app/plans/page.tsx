'use client'

import { useState, useEffect } from 'react'
import { useRouter } from 'next/navigation'
import { useAuth } from '@/lib/auth'
import s from './plans.module.css'

const FREE_FEATURES = [
  '25 messages per day',
  '50 tool calls per day',
  'Web search & code execution',
  'Memory & conversations',
  'Google services (if connected)',
]

const PRO_FEATURES = [
  'Unlimited messages',
  'Unlimited tool calls',
  'Scheduled actions & routines',
  'Priority support',
  'Everything in Free',
]

export default function PlansPage() {
  const router = useRouter()
  const { user, authFetch, refreshUser } = useAuth()
  const [currentPlan, setCurrentPlan] = useState<string>('free')
  const [loading, setLoading] = useState<string | null>(null)
  const [success, setSuccess] = useState('')

  useEffect(() => {
    if (user) setCurrentPlan(user.plan)
  }, [user])

  async function switchPlan(plan: string) {
    if (plan === currentPlan) return
    setLoading(plan)
    setSuccess('')
    try {
      const r = await authFetch('/api/auth/plan', {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ plan }),
      })
      if (!r.ok) throw new Error('Failed to update plan')
      setCurrentPlan(plan)
      await refreshUser()
      setSuccess(plan === 'pro' ? 'Upgraded to Pro!' : 'Switched to Free plan')
    } catch {
      setSuccess('Failed to update plan')
    } finally {
      setLoading(null)
    }
  }

  return (
    <div className={s.container}>
      <div className={s.inner}>
        <button className={s.back} onClick={() => router.push('/')}>
          &larr; Back to chat
        </button>

        <h1 className={s.title}>Choose your plan</h1>
        <p className={s.subtitle}>
          {currentPlan === 'pro'
            ? 'You are on the Pro plan'
            : 'You are on the Free plan'}
        </p>

        {success && <p className={s.success}>{success}</p>}

        <div className={s.grid}>
          {/* Free plan */}
          <div className={`${s.card} ${currentPlan === 'free' ? s.active : ''}`}>
            <div className={s.cardHeader}>
              <h2 className={s.planName}>Free</h2>
              <div className={s.price}>
                <span className={s.amount}>$0</span>
                <span className={s.period}>/month</span>
              </div>
            </div>
            <ul className={s.features}>
              {FREE_FEATURES.map(f => (
                <li key={f} className={s.feature}>
                  <span className={s.check}>&#10003;</span>
                  {f}
                </li>
              ))}
            </ul>
            <button
              className={`${s.planBtn} ${currentPlan === 'free' ? s.currentBtn : s.secondaryBtn}`}
              onClick={() => switchPlan('free')}
              disabled={currentPlan === 'free' || loading !== null}
            >
              {loading === 'free' ? 'Switching...' : currentPlan === 'free' ? 'Current plan' : 'Switch to Free'}
            </button>
          </div>

          {/* Pro plan */}
          <div className={`${s.card} ${currentPlan === 'pro' ? s.active : ''} ${s.proBorder}`}>
            {currentPlan !== 'pro' && <div className={s.badge}>Recommended</div>}
            <div className={s.cardHeader}>
              <h2 className={s.planName}>Pro</h2>
              <div className={s.price}>
                <span className={s.amount}>$0</span>
                <span className={s.period}>/month</span>
              </div>
              <span className={s.priceNote}>Free during beta</span>
            </div>
            <ul className={s.features}>
              {PRO_FEATURES.map(f => (
                <li key={f} className={s.feature}>
                  <span className={s.checkPro}>&#10003;</span>
                  {f}
                </li>
              ))}
            </ul>
            <button
              className={`${s.planBtn} ${currentPlan === 'pro' ? s.currentBtn : s.proBtn}`}
              onClick={() => switchPlan('pro')}
              disabled={currentPlan === 'pro' || loading !== null}
            >
              {loading === 'pro' ? 'Upgrading...' : currentPlan === 'pro' ? 'Current plan' : 'Upgrade to Pro'}
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}
