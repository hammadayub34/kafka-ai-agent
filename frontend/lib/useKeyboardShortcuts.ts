import { useEffect } from 'react'

type Shortcuts = {
  onNewChat: () => void
  onToggleSidebar: () => void
  onFocusInput: () => void
}

export function useKeyboardShortcuts({ onNewChat, onToggleSidebar, onFocusInput }: Shortcuts) {
  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement
      const isInput = target.tagName === 'INPUT' || target.tagName === 'TEXTAREA' || target.isContentEditable

      // Ctrl/Cmd+N — new chat
      if ((e.ctrlKey || e.metaKey) && e.key === 'n') {
        e.preventDefault()
        onNewChat()
        return
      }

      // Ctrl/Cmd+B — toggle sidebar
      if ((e.ctrlKey || e.metaKey) && e.key === 'b') {
        e.preventDefault()
        onToggleSidebar()
        return
      }

      // / — focus input (only when not already in an input)
      if (e.key === '/' && !isInput) {
        e.preventDefault()
        onFocusInput()
      }
    }

    document.addEventListener('keydown', handler)
    return () => document.removeEventListener('keydown', handler)
  }, [onNewChat, onToggleSidebar, onFocusInput])
}
