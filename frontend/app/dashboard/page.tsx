'use client'

import { useEffect, useState } from 'react'
import Link from 'next/link'
import { useAuth } from '@/lib/auth'
import s from './dashboard.module.css'

// ── Types ────────────────────────────────────────────────────────────────────

type Email = {
  id: string
  from_name: string
  from_email: string
  subject: string
  snippet: string
  age: string
  unread: boolean
  starred: boolean
  error?: string
}

type CalEvent = {
  id: string
  summary: string
  start: string
  end: string
  all_day: boolean
  label: string
  time: string
  location: string
  meet_link: string
  attendees: number
  error?: string
}

type Task = {
  id: string
  title: string
  notes: string
  due: string
  due_label: string
  overdue: boolean
  status: string
  error?: string
}

type Weather = {
  temp: number
  high: number
  low: number
  code: number
  wind: number
  humidity: number
  description: string
  daily: Array<{
    date: string
    day: string
    high: number
    low: number
    code: number
    description: string
  }>
}

type NewsItem = {
  title: string
  body: string
  source: string
  url: string
  age: string
  error?: string
}

type DashboardData = {
  timestamp: string
  date: string
  time: string
  timezone: string
  plan: string
  google_connected: boolean
  emails: Email[]
  events: CalEvent[]
  tasks: Task[]
  news: NewsItem[]
}

// ── Weather code → description + icon ────────────────────────────────────────

const WMO_CODES: Record<number, [string, string]> = {
  0: ['Clear sky', '☀'],
  1: ['Mainly clear', '🌤'],
  2: ['Partly cloudy', '⛅'],
  3: ['Overcast', '☁'],
  45: ['Fog', '🌫'],
  48: ['Rime fog', '🌫'],
  51: ['Light drizzle', '🌦'],
  53: ['Drizzle', '🌦'],
  55: ['Dense drizzle', '🌧'],
  61: ['Light rain', '🌦'],
  63: ['Rain', '🌧'],
  65: ['Heavy rain', '🌧'],
  71: ['Light snow', '🌨'],
  73: ['Snow', '🌨'],
  75: ['Heavy snow', '❄'],
  80: ['Rain showers', '🌦'],
  81: ['Moderate showers', '🌧'],
  82: ['Violent showers', '⛈'],
  95: ['Thunderstorm', '⛈'],
  96: ['Thunderstorm + hail', '⛈'],
  99: ['Thunderstorm + heavy hail', '⛈'],
}

function weatherInfo(code: number): [string, string] {
  return WMO_CODES[code] ?? ['Unknown', '🌡']
}

const DAY_NAMES = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat']

// ── Component ────────────────────────────────────────────────────────────────

export default function DashboardPage() {
  const { authFetch } = useAuth()
  const [data, setData] = useState<DashboardData | null>(null)
  const [weather, setWeather] = useState<Weather | null>(null)
  const [weatherError, setWeatherError] = useState('')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [locationName, setLocationName] = useState('')

  // Fetch dashboard data from backend
  useEffect(() => {
    authFetch('/api/dashboard')
      .then(r => { if (!r.ok) throw new Error(`HTTP ${r.status}`); return r.json() })
      .then(setData)
      .catch(e => setError(e.message))
      .finally(() => setLoading(false))
  }, [authFetch])

  // Fetch weather from Open-Meteo (free, no API key)
  useEffect(() => {
    const reverseGeocode = async (lat: number, lon: number) => {
      try {
        const res = await fetch(
          `https://nominatim.openstreetmap.org/reverse?lat=${lat}&lon=${lon}&format=json&zoom=10`
        )
        if (!res.ok) return
        const data = await res.json()
        const city = data.address?.city || data.address?.town || data.address?.village || data.address?.state || ''
        if (city) setLocationName(city)
      } catch { /* keep existing name */ }
    }

    const fetchWeather = async (lat: number, lon: number) => {
      try {
        // Get weather
        const url = `https://api.open-meteo.com/v1/forecast?latitude=${lat}&longitude=${lon}` +
          `&current=temperature_2m,relative_humidity_2m,weather_code,wind_speed_10m` +
          `&daily=weather_code,temperature_2m_max,temperature_2m_min` +
          `&timezone=auto&forecast_days=7`

        const res = await fetch(url)
        if (!res.ok) throw new Error(`Weather API: ${res.status}`)
        const w = await res.json()

        const current = w.current
        const daily = w.daily

        const forecast = daily.time.map((date: string, i: number) => {
          const d = new Date(date + 'T12:00:00')
          return {
            date,
            day: i === 0 ? 'Today' : i === 1 ? 'Tomorrow' : DAY_NAMES[d.getDay()],
            high: Math.round(daily.temperature_2m_max[i]),
            low: Math.round(daily.temperature_2m_min[i]),
            code: daily.weather_code[i],
            description: weatherInfo(daily.weather_code[i])[0],
          }
        })

        setWeather({
          temp: Math.round(current.temperature_2m),
          high: forecast[0].high,
          low: forecast[0].low,
          code: current.weather_code,
          wind: Math.round(current.wind_speed_10m),
          humidity: current.relative_humidity_2m,
          description: weatherInfo(current.weather_code)[0],
          daily: forecast,
        })
      } catch (e) {
        setWeatherError(e instanceof Error ? e.message : 'Failed to fetch weather')
      }
    }

    // Try browser geolocation, fallback to Karachi coordinates
    if (navigator.geolocation) {
      navigator.geolocation.getCurrentPosition(
        pos => {
          setLocationName('Loading...')
          reverseGeocode(pos.coords.latitude, pos.coords.longitude)
          fetchWeather(pos.coords.latitude, pos.coords.longitude)
        },
        () => {
          // Fallback: Karachi
          setLocationName('Karachi')
          fetchWeather(24.8607, 67.0011)
        },
        { timeout: 5000 }
      )
    } else {
      setLocationName('Karachi')
      fetchWeather(24.8607, 67.0011)
    }
  }, [])

  if (loading) return <div className={s.page}><div className={s.inner}><div className={s.loading}>Loading dashboard...</div></div></div>
  if (error) return <div className={s.page}><div className={s.inner}><div className={s.error}>Error: {error}</div></div></div>
  if (!data) return null

  const [, weatherIcon] = weather ? weatherInfo(weather.code) : ['', '']
  const isFree = data.plan === 'free'
  const googleOk = data.google_connected
  const googleBlocked = isFree || !googleOk
  const unreadCount = googleBlocked ? 0 : data.emails.filter(e => e.unread && !e.error).length
  const overdueCount = googleBlocked ? 0 : data.tasks.filter(t => t.overdue && !t.error).length
  const todayEvents = googleBlocked ? [] : data.events.filter(e => e.label === 'Today' && !e.error)

  return (
    <div className={s.page}>
    <div className={s.inner}>
      {/* Header */}
      <header className={s.header}>
        <Link href="/" className={s.back}>← Back to chat</Link>
        <h1 className={s.title}>Dashboard</h1>
        <span className={s.subtitle}>{data.date} · {data.time}</span>
      </header>

      {/* Quick stats */}
      <div className={s.stats}>
        <div className={`${s.stat} ${googleBlocked ? s.statDisabled : ''}`}>
          <span className={s.statValue}>{googleBlocked ? '--' : unreadCount}</span>
          <span className={s.statLabel}>Unread</span>
        </div>
        <div className={`${s.stat} ${googleBlocked ? s.statDisabled : ''}`}>
          <span className={s.statValue}>{googleBlocked ? '--' : todayEvents.length}</span>
          <span className={s.statLabel}>Today&apos;s events</span>
        </div>
        <div className={`${s.stat} ${googleBlocked ? s.statDisabled : ''}`}>
          <span className={s.statValue}>{googleBlocked ? '--' : data.tasks.filter(t => !t.error).length}</span>
          <span className={s.statLabel}>Tasks</span>
        </div>
        {!googleBlocked && overdueCount > 0 && (
          <div className={`${s.stat} ${s.statAlert}`}>
            <span className={s.statValue}>{overdueCount}</span>
            <span className={s.statLabel}>Overdue</span>
          </div>
        )}
      </div>

      {/* Weather */}
      <section className={s.card}>
        <div className={s.cardHeader}>
          <h2 className={s.cardTitle}>Weather</h2>
          <span className={s.cardMeta}>{locationName}</span>
        </div>
        {weatherError ? (
          <div className={s.cardEmpty}>{weatherError}</div>
        ) : !weather ? (
          <div className={s.cardEmpty}>Loading weather...</div>
        ) : (
          <>
            <div className={s.weatherMain}>
              <span className={s.weatherIcon}>{weatherIcon}</span>
              <div className={s.weatherTemp}>
                <span className={s.tempNow}>{weather.temp}°</span>
                <span className={s.tempRange}>H:{weather.high}° L:{weather.low}°</span>
              </div>
              <div className={s.weatherDetail}>
                <span>{weather.description}</span>
                <span>Wind: {weather.wind} km/h</span>
                <span>Humidity: {weather.humidity}%</span>
              </div>
            </div>
            <div className={s.forecast}>
              {weather.daily.map(d => {
                const [, icon] = weatherInfo(d.code)
                return (
                  <div key={d.date} className={s.forecastDay}>
                    <span className={s.forecastLabel}>{d.day}</span>
                    <span className={s.forecastIcon}>{icon}</span>
                    <span className={s.forecastTemp}>{d.high}°</span>
                    <span className={s.forecastLow}>{d.low}°</span>
                  </div>
                )
              })}
            </div>
          </>
        )}
      </section>

      {/* News */}
      <section className={s.card}>
        <div className={s.cardHeader}>
          <h2 className={s.cardTitle}>Top News</h2>
          <span className={s.cardMeta}>{data.news?.filter(n => !n.error).length || 0} articles</span>
        </div>
        {!data.news || data.news.length === 0 || data.news[0]?.error ? (
          <div className={s.cardEmpty}>
            {data.news?.[0]?.error ? `Error: ${data.news[0].error}` : 'No news available'}
          </div>
        ) : (
          <div className={s.newsList}>
            {data.news.filter(n => !n.error).map((article, i) => (
              <a
                key={i}
                href={article.url}
                target="_blank"
                rel="noreferrer"
                className={s.newsRow}
              >
                <div className={s.newsContent}>
                  <span className={s.newsTitle}>{article.title}</span>
                  {article.body && <span className={s.newsBody}>{article.body}</span>}
                </div>
                <div className={s.newsMeta}>
                  <span className={s.newsSource}>{article.source}</span>
                  {article.age && <span className={s.newsAge}>{article.age}</span>}
                </div>
              </a>
            ))}
          </div>
        )}
      </section>

      {/* Calendar */}
      <section className={`${s.card} ${googleBlocked ? s.cardLocked : ''}`}>
        <div className={s.cardHeader}>
          <h2 className={s.cardTitle}>Upcoming Events</h2>
          {!googleBlocked && <span className={s.cardMeta}>{data.events.filter(e => !e.error).length} events</span>}
        </div>
        {googleBlocked ? (
          <div className={s.lockedOverlay}>
            <span className={s.lockIcon}>🔒</span>
            <span className={s.lockText}>
              {isFree ? 'Upgrade to Pro to view your calendar' : 'Connect Google to view your calendar'}
            </span>
            <Link href={isFree ? '/plans' : '/'} className={s.lockBtn}>
              {isFree ? 'Upgrade to Pro' : 'Connect Google'}
            </Link>
          </div>
        ) : data.events.length === 0 || data.events[0]?.error ? (
          <div className={s.cardEmpty}>
            {data.events[0]?.error ? `Error: ${data.events[0].error}` : 'No upcoming events'}
          </div>
        ) : (
          <div className={s.eventList}>
            {data.events.filter(e => !e.error).map(ev => (
              <div key={ev.id} className={s.eventRow}>
                <div className={s.eventTime}>
                  <span className={s.eventLabel}>{ev.label}</span>
                  <span className={s.eventClock}>{ev.time}</span>
                </div>
                <div className={s.eventInfo}>
                  <span className={s.eventTitle}>{ev.summary}</span>
                  <div className={s.eventMeta}>
                    {ev.location && <span>📍 {ev.location}</span>}
                    {ev.meet_link && <a href={ev.meet_link} target="_blank" rel="noreferrer" className={s.meetLink}>📹 Join Meet</a>}
                    {ev.attendees > 0 && <span>👥 {ev.attendees}</span>}
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
      </section>

      {/* Emails */}
      <section className={`${s.card} ${googleBlocked ? s.cardLocked : ''}`}>
        <div className={s.cardHeader}>
          <h2 className={s.cardTitle}>Recent Emails</h2>
          {!googleBlocked && <span className={s.cardMeta}>{unreadCount} unread</span>}
        </div>
        {googleBlocked ? (
          <div className={s.lockedOverlay}>
            <span className={s.lockIcon}>🔒</span>
            <span className={s.lockText}>
              {isFree ? 'Upgrade to Pro to view your emails' : 'Connect Google to view your emails'}
            </span>
            <Link href={isFree ? '/plans' : '/'} className={s.lockBtn}>
              {isFree ? 'Upgrade to Pro' : 'Connect Google'}
            </Link>
          </div>
        ) : data.emails.length === 0 || data.emails[0]?.error ? (
          <div className={s.cardEmpty}>
            {data.emails[0]?.error ? `Error: ${data.emails[0].error}` : 'No emails'}
          </div>
        ) : (
          <div className={s.emailList}>
            {data.emails.filter(e => !e.error).map(em => (
              <div key={em.id} className={`${s.emailRow} ${em.unread ? s.emailUnread : ''}`}>
                <div className={s.emailHeader}>
                  <span className={s.emailSender}>
                    {em.unread && <span className={s.unreadDot}>●</span>}
                    {em.starred && <span className={s.starBadge}>⭐</span>}
                    {em.from_name}
                  </span>
                  <span className={s.emailAge}>{em.age}</span>
                </div>
                <div className={s.emailSubject}>{em.subject}</div>
                <div className={s.emailSnippet}>{em.snippet}</div>
              </div>
            ))}
          </div>
        )}
      </section>

      {/* Tasks */}
      <section className={`${s.card} ${googleBlocked ? s.cardLocked : ''}`}>
        <div className={s.cardHeader}>
          <h2 className={s.cardTitle}>Tasks</h2>
          {!googleBlocked && (
            <span className={s.cardMeta}>
              {data.tasks.filter(t => !t.error).length} pending
              {overdueCount > 0 && <span className={s.overdueBadge}> · {overdueCount} overdue</span>}
            </span>
          )}
        </div>
        {googleBlocked ? (
          <div className={s.lockedOverlay}>
            <span className={s.lockIcon}>🔒</span>
            <span className={s.lockText}>
              {isFree ? 'Upgrade to Pro to view your tasks' : 'Connect Google to view your tasks'}
            </span>
            <Link href={isFree ? '/plans' : '/'} className={s.lockBtn}>
              {isFree ? 'Upgrade to Pro' : 'Connect Google'}
            </Link>
          </div>
        ) : data.tasks.length === 0 || data.tasks[0]?.error ? (
          <div className={s.cardEmpty}>
            {data.tasks[0]?.error ? `Error: ${data.tasks[0].error}` : 'All tasks done!'}
          </div>
        ) : (
          <div className={s.taskList}>
            {data.tasks.filter(t => !t.error).map(task => (
              <div key={task.id} className={`${s.taskRow} ${task.overdue ? s.taskOverdue : ''}`}>
                <span className={s.taskCheck}>{task.status === 'completed' ? '✅' : task.overdue ? '🔴' : '⬜'}</span>
                <div className={s.taskInfo}>
                  <span className={s.taskTitle}>{task.title}</span>
                  {task.due_label && (
                    <span className={`${s.taskDue} ${task.overdue ? s.taskDueOverdue : ''}`}>
                      {task.due_label}
                    </span>
                  )}
                  {task.notes && <span className={s.taskNotes}>{task.notes}</span>}
                </div>
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
    </div>
  )
}
