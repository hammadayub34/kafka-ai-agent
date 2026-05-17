export type ToolRow = {
  type: 'call' | 'result' | 'info'
  text: string
}

export type Attachment = {
  name: string
  kind: 'image' | 'text' | 'unsupported'
  dataUrl?: string   // base64 preview for images
}

export type Message = {
  id: string
  role: 'user' | 'agent'
  content: string
  toolRows: ToolRow[]
  time: string
  streaming?: boolean
  attachment?: Attachment
  confirm?: {
    action: string
    status: 'pending' | 'approved' | 'denied'
  }
  feedback?: 'up' | 'down'
  suggestions?: string[]
}

export type Conversation = {
  id: string
  title: string
  msgs: Message[]
  createdAt: string
  pinned?: boolean
}

export type SSEEvent = {
  type: 'token' | 'tool_call' | 'tool_result' | 'info' | 'error' | 'confirm'
  content: string
}

export type AgentCallbacks = {
  onToken: (t: string) => void
  onToolCall: (c: string) => void
  onToolResult: (c: string) => void
  onInfo: (c: string) => void
  onError: (c: string) => void
  onConfirm: (action: string) => void
  onDone: () => void
}

export type User = {
  id: string
  email: string
  name: string
  plan: 'free' | 'pro'
  email_verified: boolean
  google_connected: boolean
  timezone: string
  briefing_email: string
  briefing_enabled: boolean
  briefing_time: string
  created_at: string | null
}
