'use client'

type Props = {
  title: string
  modelLabel: string
  statusClass: string
  onToggleSidebar: () => void
}

export default function Header({ title, modelLabel, statusClass, onToggleSidebar }: Props) {
  return (
    <header className="app-header">
      <button
        className="icon-btn"
        onClick={onToggleSidebar}
        title="Toggle sidebar (Ctrl+B)"
      >
        <svg width="18" height="18" viewBox="0 0 18 18" fill="none">
          <path d="M2 4.5h14M2 9h14M2 13.5h14"
            stroke="currentColor" strokeWidth="1.6" strokeLinecap="round"/>
        </svg>
      </button>

      <span className="app-header-title">
        {title === 'New conversation' ? 'Kafka' : title}
      </span>

      <div className="app-header-right">
        <div className="model-badge">
          <div className={`status-dot ${statusClass}`} />
          <span>{modelLabel}</span>
        </div>
      </div>
    </header>
  )
}
