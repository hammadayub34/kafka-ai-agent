'use client'

import type { Toast as ToastType } from '@/lib/useToast'
import s from './Toast.module.css'

type Props = {
  toasts: ToastType[]
  onDismiss: (id: number) => void
}

export default function ToastContainer({ toasts, onDismiss }: Props) {
  if (toasts.length === 0) return null

  return (
    <div className={s.container}>
      {toasts.map(t => (
        <div key={t.id} className={`${s.toast} ${s[t.type]}`}>
          <span className={s.msg}>{t.message}</span>
          <button className={s.close} onClick={() => onDismiss(t.id)}>x</button>
        </div>
      ))}
    </div>
  )
}
