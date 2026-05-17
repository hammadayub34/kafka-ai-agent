import type { Metadata } from 'next'
import { DM_Mono, Instrument_Serif } from 'next/font/google'
import { AuthProvider } from '@/lib/auth'
import './globals.css'

const dmMono = DM_Mono({
  weight: ['300', '400', '500'],
  subsets: ['latin'],
  variable: '--loaded-mono',
  display: 'swap',
})

const instrumentSerif = Instrument_Serif({
  weight: '400',
  style: ['normal', 'italic'],
  subsets: ['latin'],
  variable: '--loaded-serif',
  display: 'swap',
})

export const metadata: Metadata = {
  title: 'Signal — AI Assistant',
  description: 'Personal AI agent with web, email & calendar access',
}

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html
      lang="en"
      data-theme="dark"
      suppressHydrationWarning
      className={`${dmMono.variable} ${instrumentSerif.variable}`}
    >
      <head>
        <script
          dangerouslySetInnerHTML={{
            __html: `try{var t=localStorage.getItem('kafka_theme');if(t==='light'||t==='dark')document.documentElement.setAttribute('data-theme',t)}catch(e){}`,
          }}
        />
      </head>
      <body><AuthProvider>{children}</AuthProvider></body>
    </html>
  )
}
