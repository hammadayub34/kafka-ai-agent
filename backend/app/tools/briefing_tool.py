"""
Morning Briefing Tool
━━━━━━━━━━━━━━━━━━━━━
Orchestrates weather + email digest + calendar + tasks + news into a
single formatted morning summary. One command to start your day.

Also provides send_briefing_email() which generates a beautifully formatted
HTML email and sends it via Gmail.
"""
import re
import base64
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

import httpx

from app.core.config import settings
from app.core.google_services import get_service
from app.tools.email_digest import email_digest
from app.tools.calendar_tool import fetch_calendar_events
from app.tools.tasks_tool import list_tasks
from app.tools.news_tool import fetch_news, fetch_news_json

TZ_NAME = settings.timezone
TZ = ZoneInfo(TZ_NAME)

# Fallback coordinates (Karachi) — used only if IP geolocation fails
_FALLBACK_LAT, _FALLBACK_LON = 24.8607, 67.0011
_FALLBACK_CITY = "Karachi"

# Cached location — resolved once via IP geolocation, reused thereafter
_cached_location: dict | None = None


def _detect_location() -> dict:
    """
    Detect the user's city, latitude, and longitude via IP geolocation.
    Caches the result so we only call the API once per server lifetime.
    Falls back to Karachi if detection fails.
    """
    global _cached_location
    if _cached_location is not None:
        return _cached_location

    try:
        with httpx.Client(timeout=5) as client:
            r = client.get("http://ip-api.com/json/?fields=city,lat,lon,status")
            r.raise_for_status()
            data = r.json()
        if data.get("status") == "success":
            _cached_location = {
                "city": data.get("city", _FALLBACK_CITY),
                "lat": data.get("lat", _FALLBACK_LAT),
                "lon": data.get("lon", _FALLBACK_LON),
            }
            return _cached_location
    except Exception:
        pass

    _cached_location = {"city": _FALLBACK_CITY, "lat": _FALLBACK_LAT, "lon": _FALLBACK_LON}
    return _cached_location

_WMO_CODES: dict[int, str] = {
    0: "Clear sky ☀",       1: "Mainly clear 🌤",    2: "Partly cloudy ⛅",
    3: "Overcast ☁",        45: "Fog 🌫",             48: "Rime fog 🌫",
    51: "Light drizzle 🌦",  53: "Drizzle 🌦",         55: "Dense drizzle 🌧",
    61: "Light rain 🌦",     63: "Rain 🌧",            65: "Heavy rain 🌧",
    71: "Light snow 🌨",     73: "Snow 🌨",            75: "Heavy snow ❄",
    80: "Rain showers 🌦",   81: "Moderate showers 🌧", 82: "Violent showers ⛈",
    95: "Thunderstorm ⛈",   96: "Thunderstorm + hail ⛈", 99: "Heavy hail ⛈",
}

_WMO_ICONS: dict[int, str] = {
    0: "☀️", 1: "🌤️", 2: "⛅", 3: "☁️", 45: "🌫️", 48: "🌫️",
    51: "🌦️", 53: "🌦️", 55: "🌧️", 61: "🌦️", 63: "🌧️", 65: "🌧️",
    71: "🌨️", 73: "🌨️", 75: "❄️", 80: "🌦️", 81: "🌧️", 82: "⛈️",
    95: "⛈️", 96: "⛈️", 99: "⛈️",
}


# ── Weather fetchers ─────────────────────────────────────────────────────────

def _fetch_weather() -> str:
    """Fetch current weather + today's high/low from Open-Meteo (markdown). Auto-detects city."""
    loc = _detect_location()
    try:
        url = (
            f"https://api.open-meteo.com/v1/forecast?"
            f"latitude={loc['lat']}&longitude={loc['lon']}"
            f"&current=temperature_2m,weather_code,wind_speed_10m,relative_humidity_2m"
            f"&daily=temperature_2m_max,temperature_2m_min"
            f"&timezone=auto&forecast_days=1"
        )
        with httpx.Client(timeout=10) as client:
            r = client.get(url)
            r.raise_for_status()
            data = r.json()

        cur = data["current"]
        daily = data["daily"]
        code = cur.get("weather_code", 0)
        desc = _WMO_CODES.get(code, f"Code {code}")
        temp = round(cur["temperature_2m"])
        wind = round(cur["wind_speed_10m"])
        hum = cur["relative_humidity_2m"]
        hi = round(daily["temperature_2m_max"][0])
        lo = round(daily["temperature_2m_min"][0])

        return (
            f"📍 **{loc['city']}** — {temp}°C, {desc}\n"
            f"   H: {hi}° · L: {lo}° · Wind: {wind} km/h · Humidity: {hum}%"
        )
    except Exception as e:
        return f"Weather unavailable: {e}"


def _fetch_weather_data() -> dict:
    """Fetch weather as structured dict for HTML template. Auto-detects city."""
    loc = _detect_location()
    try:
        url = (
            f"https://api.open-meteo.com/v1/forecast?"
            f"latitude={loc['lat']}&longitude={loc['lon']}"
            f"&current=temperature_2m,weather_code,wind_speed_10m,relative_humidity_2m"
            f"&daily=temperature_2m_max,temperature_2m_min"
            f"&timezone=auto&forecast_days=1"
        )
        with httpx.Client(timeout=10) as client:
            r = client.get(url)
            r.raise_for_status()
            data = r.json()
        cur = data["current"]
        daily = data["daily"]
        code = cur.get("weather_code", 0)
        return {
            "city": loc["city"],
            "temp": round(cur["temperature_2m"]),
            "high": round(daily["temperature_2m_max"][0]),
            "low": round(daily["temperature_2m_min"][0]),
            "description": _WMO_CODES.get(code, "Unknown"),
            "icon": _WMO_ICONS.get(code, "🌡️"),
            "wind": round(cur["wind_speed_10m"]),
            "humidity": cur["relative_humidity_2m"],
        }
    except Exception:
        return {}


# ── Calendar data fetcher ────────────────────────────────────────────────────

def _fetch_events_data(max_results: int = 8) -> list[dict]:
    """Fetch calendar events as structured list for HTML template."""
    try:
        svc = get_service("calendar", "v3")
        now_utc = datetime.now(timezone.utc).isoformat()
        result = svc.events().list(
            calendarId="primary", timeMin=now_utc,
            maxResults=max_results, singleEvents=True, orderBy="startTime",
        ).execute()
        events = result.get("items", [])
        now = datetime.now(TZ)
        out = []
        for e in events:
            start_raw = e["start"].get("dateTime", e["start"].get("date", ""))
            all_day = "date" in e.get("start", {}) and "dateTime" not in e.get("start", {})
            start_dt = None
            try:
                if "T" in start_raw:
                    start_dt = datetime.fromisoformat(start_raw.replace("Z", "+00:00")).astimezone(TZ)
                else:
                    start_dt = datetime.strptime(start_raw, "%Y-%m-%d").replace(tzinfo=TZ)
            except Exception:
                pass
            label = ""
            if start_dt:
                delta = (start_dt.date() - now.date()).days
                if delta == 0: label = "Today"
                elif delta == 1: label = "Tomorrow"
                elif 2 <= delta <= 6: label = f"In {delta} days"
                else: label = start_dt.strftime("%a, %d %b")
            time_str = start_dt.strftime("%I:%M %p").lstrip("0") if start_dt and not all_day else "All day"
            meet = ""
            for ep in e.get("conferenceData", {}).get("entryPoints", []):
                if ep.get("entryPointType") == "video":
                    meet = ep.get("uri", "")
                    break
            out.append({
                "summary": e.get("summary", "Untitled"),
                "time": time_str,
                "label": label,
                "location": e.get("location", ""),
                "meet_link": meet,
                "attendees": len(e.get("attendees", [])),
            })
        return out
    except Exception:
        return []


# ── Tasks data fetcher ───────────────────────────────────────────────────────

def _fetch_tasks_data(max_results: int = 10) -> list[dict]:
    """Fetch tasks as structured list for HTML template."""
    try:
        svc = get_service("tasks", "v1")
        result = svc.tasks().list(
            tasklist="@default", maxResults=max_results, showCompleted=False,
        ).execute()
        tasks = result.get("items", [])
        now = datetime.now(TZ)
        out = []
        for t in tasks:
            due = t.get("due", "")
            due_label = ""
            overdue = False
            if due:
                try:
                    due_dt = datetime.fromisoformat(due.replace("Z", "+00:00")).astimezone(TZ)
                    delta = (due_dt.date() - now.date()).days
                    if delta < 0:
                        due_label = f"Overdue ({abs(delta)}d)"
                        overdue = True
                    elif delta == 0: due_label = "Today"
                    elif delta == 1: due_label = "Tomorrow"
                    elif delta <= 6: due_label = f"In {delta} days"
                    else: due_label = due_dt.strftime("%d %b")
                except Exception:
                    pass
            out.append({
                "title": t.get("title", "Untitled"),
                "due_label": due_label,
                "overdue": overdue,
                "notes": (t.get("notes") or "")[:80],
            })
        return out
    except Exception:
        return []


# ── Emails data fetcher ─────────────────────────────────────────────────────

def _fetch_unread_data(max_results: int = 8) -> list[dict]:
    """Fetch unread emails as structured list for HTML template."""
    try:
        svc = get_service("gmail", "v1")
        result = svc.users().messages().list(
            userId="me", q="is:inbox is:unread", maxResults=max_results,
        ).execute()
        msgs = result.get("messages", [])
        out = []
        for m in msgs:
            full = svc.users().messages().get(
                userId="me", id=m["id"], format="metadata",
                metadataHeaders=["Subject", "From"],
            ).execute()
            headers = {h["name"]: h["value"] for h in full["payload"]["headers"]}
            from_raw = headers.get("From", "")
            name_match = re.match(r'^"?([^"<]+)"?\s*<', from_raw)
            sender = name_match.group(1).strip() if name_match else from_raw
            out.append({
                "sender": sender,
                "subject": headers.get("Subject", "(No subject)"),
                "snippet": full.get("snippet", "")[:100],
            })
        return out
    except Exception:
        return []


# ── Markdown briefing (for chat) ─────────────────────────────────────────────

def morning_briefing(include_news: bool = True, news_topic: str = "") -> str:
    """
    Generate a full morning briefing with:
      - Current date/time
      - Weather summary
      - Email digest (unread, prioritized)
      - Today's calendar events
      - Pending/overdue tasks
      - Top news headlines (optional)
    """
    now = datetime.now(TZ)
    greeting = "Good morning" if now.hour < 12 else "Good afternoon" if now.hour < 17 else "Good evening"

    sections: list[str] = []

    # ── Header ──
    sections.append(
        f"# ☀ {greeting}!\n"
        f"**{now.strftime('%A, %d %B %Y')}** — {now.strftime('%I:%M %p').lstrip('0')} ({TZ_NAME})\n"
    )

    # ── Weather ──
    sections.append(f"## 🌤 Weather\n{_fetch_weather()}\n")

    # ── Calendar ──
    try:
        cal_text = fetch_calendar_events(max_results=8)
        if cal_text and "no upcoming event" not in cal_text.lower():
            sections.append(f"## 📅 Today's Schedule\n{cal_text}\n")
        else:
            sections.append("## 📅 Today's Schedule\nNo meetings today — clear day ahead!\n")
    except Exception:
        sections.append("## 📅 Calendar\nUnable to load calendar.\n")

    # ── Email Digest ──
    try:
        digest = email_digest(max_results=10)
        sections.append(f"## 📧 Email Summary\n{digest}\n")
    except Exception:
        sections.append("## 📧 Email Summary\nUnable to load emails.\n")

    # ── Tasks ──
    try:
        tasks_text = list_tasks(tasklist="default", max_results=10, show_completed=False)
        if tasks_text and "no pending tasks" not in tasks_text.lower():
            sections.append(f"## 📋 Tasks\n{tasks_text}\n")
        else:
            sections.append("## 📋 Tasks\nAll clear — no pending tasks!\n")
    except Exception:
        sections.append("## 📋 Tasks\nUnable to load tasks.\n")

    # ── News ──
    if include_news:
        try:
            news = fetch_news(topic=news_topic, max_results=5)
            sections.append(f"## 📰 News\n{news}\n")
        except Exception:
            sections.append("## 📰 News\nUnable to load news.\n")

    sections.append("---\n*That's your briefing. Have a productive day!*")

    return "\n".join(sections)


# ── HTML email template ──────────────────────────────────────────────────────

def _build_briefing_html(news_topic: str = "") -> str:
    """Build a beautifully formatted HTML email for the morning briefing."""
    now = datetime.now(TZ)
    greeting = "Good morning" if now.hour < 12 else "Good afternoon" if now.hour < 17 else "Good evening"
    date_str = now.strftime("%A, %d %B %Y")
    time_str = now.strftime("%I:%M %p").lstrip("0")

    # Gather all data
    weather = _fetch_weather_data()
    events = _fetch_events_data(max_results=8)
    emails = _fetch_unread_data(max_results=8)
    tasks = _fetch_tasks_data(max_results=10)
    news = fetch_news_json(topic=news_topic or "top global news", max_results=6)

    # ── Build HTML ──
    html = f"""<!DOCTYPE html>
<html>
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"></head>
<body style="margin:0;padding:0;background:#0d0c0b;font-family:'Segoe UI',Roboto,Helvetica,Arial,sans-serif;">
<table width="100%" cellpadding="0" cellspacing="0" style="background:#0d0c0b;padding:20px 0;">
<tr><td align="center">
<table width="600" cellpadding="0" cellspacing="0" style="background:#141210;border-radius:12px;border:1px solid #242018;overflow:hidden;">

<!-- Header -->
<tr><td style="background:linear-gradient(135deg,#1a1714,#242018);padding:32px 28px 24px;">
  <div style="font-size:32px;margin-bottom:4px;">☀️</div>
  <div style="font-size:24px;font-weight:700;color:#f0ebe3;margin-bottom:4px;">{greeting}!</div>
  <div style="font-size:13px;color:#a8977f;">{date_str} · {time_str} ({TZ_NAME})</div>
</td></tr>
"""

    # ── Weather Section ──
    if weather:
        html += f"""
<tr><td style="padding:20px 28px 12px;">
  <div style="font-size:11px;font-weight:600;text-transform:uppercase;letter-spacing:1.5px;color:#e8943e;margin-bottom:12px;">🌤️ Weather — {weather.get('city', _detect_location()['city'])}</div>
  <table width="100%" cellpadding="0" cellspacing="0" style="background:#1c1a17;border-radius:8px;border:1px solid #242018;">
  <tr>
    <td style="padding:16px 20px;" width="80">
      <div style="font-size:38px;text-align:center;">{weather['icon']}</div>
    </td>
    <td style="padding:16px 0;">
      <div style="font-size:28px;font-weight:700;color:#f0ebe3;">{weather['temp']}°C</div>
      <div style="font-size:12px;color:#a8977f;margin-top:2px;">{weather['description']}</div>
    </td>
    <td style="padding:16px 20px;text-align:right;">
      <div style="font-size:12px;color:#5a4f3f;">H: {weather['high']}° · L: {weather['low']}°</div>
      <div style="font-size:12px;color:#5a4f3f;margin-top:2px;">Wind: {weather['wind']} km/h</div>
      <div style="font-size:12px;color:#5a4f3f;margin-top:2px;">Humidity: {weather['humidity']}%</div>
    </td>
  </tr>
  </table>
</td></tr>
"""

    # ── Calendar Section ──
    html += """
<tr><td style="padding:20px 28px 12px;">
  <div style="font-size:11px;font-weight:600;text-transform:uppercase;letter-spacing:1.5px;color:#e8943e;margin-bottom:12px;">📅 Today's Schedule</div>
"""
    if events:
        html += '  <table width="100%" cellpadding="0" cellspacing="0" style="background:#1c1a17;border-radius:8px;border:1px solid #242018;">'
        for i, ev in enumerate(events):
            border = "border-bottom:1px solid #242018;" if i < len(events) - 1 else ""
            meet_html = f' · <a href="{ev["meet_link"]}" style="color:#e8943e;text-decoration:none;">📹 Join Meet</a>' if ev["meet_link"] else ""
            attendees_html = f' · 👥 {ev["attendees"]}' if ev["attendees"] > 0 else ""
            location_html = f' · 📍 {ev["location"]}' if ev["location"] else ""
            html += f"""
    <tr><td style="padding:10px 16px;{border}">
      <div style="display:flex;">
        <span style="color:#e8943e;font-size:10px;font-weight:600;text-transform:uppercase;letter-spacing:0.5px;">{ev['label']}</span>
        <span style="color:#5a4f3f;font-size:11px;margin-left:8px;">{ev['time']}</span>
      </div>
      <div style="font-size:13px;font-weight:500;color:#f0ebe3;margin-top:2px;">{ev['summary']}</div>
      <div style="font-size:11px;color:#5a4f3f;margin-top:2px;">{location_html}{meet_html}{attendees_html}</div>
    </td></tr>"""
        html += "\n  </table>"
    else:
        html += '  <div style="background:#1c1a17;border-radius:8px;border:1px solid #242018;padding:16px;text-align:center;color:#5a4f3f;font-size:13px;">No meetings today — clear day ahead! 🎉</div>'
    html += "\n</td></tr>"

    # ── Emails Section ──
    html += """
<tr><td style="padding:20px 28px 12px;">
  <div style="font-size:11px;font-weight:600;text-transform:uppercase;letter-spacing:1.5px;color:#e8943e;margin-bottom:12px;">📧 Unread Emails"""
    html += f" ({len(emails)})" if emails else ""
    html += "</div>\n"
    if emails:
        html += '  <table width="100%" cellpadding="0" cellspacing="0" style="background:#1c1a17;border-radius:8px;border:1px solid #242018;">'
        for i, em in enumerate(emails):
            border = "border-bottom:1px solid #242018;" if i < len(emails) - 1 else ""
            html += f"""
    <tr><td style="padding:10px 16px;{border}">
      <div style="font-size:12px;font-weight:600;color:#f0ebe3;">{em['sender']}</div>
      <div style="font-size:12px;color:#a8977f;margin-top:1px;">{em['subject']}</div>
      <div style="font-size:11px;color:#5a4f3f;margin-top:1px;">{em['snippet']}</div>
    </td></tr>"""
        html += "\n  </table>"
    else:
        html += '  <div style="background:#1c1a17;border-radius:8px;border:1px solid #242018;padding:16px;text-align:center;color:#5a4f3f;font-size:13px;">Inbox zero! ✅</div>'
    html += "\n</td></tr>"

    # ── Tasks Section ──
    overdue_count = sum(1 for t in tasks if t["overdue"])
    html += f"""
<tr><td style="padding:20px 28px 12px;">
  <div style="font-size:11px;font-weight:600;text-transform:uppercase;letter-spacing:1.5px;color:#e8943e;margin-bottom:12px;">📋 Tasks ({len(tasks)} pending{f', {overdue_count} overdue' if overdue_count else ''})</div>
"""
    if tasks:
        html += '  <table width="100%" cellpadding="0" cellspacing="0" style="background:#1c1a17;border-radius:8px;border:1px solid #242018;">'
        for i, task in enumerate(tasks):
            border = "border-bottom:1px solid #242018;" if i < len(tasks) - 1 else ""
            icon = "🔴" if task["overdue"] else "⬜"
            due_color = "#c05a5a" if task["overdue"] else "#5a4f3f"
            due_html = f'<span style="color:{due_color};font-size:11px;margin-left:8px;">{task["due_label"]}</span>' if task["due_label"] else ""
            bg = "background:rgba(192,90,90,0.06);" if task["overdue"] else ""
            html += f"""
    <tr><td style="padding:10px 16px;{border}{bg}">
      <div style="font-size:13px;color:#f0ebe3;">{icon} {task['title']}{due_html}</div>
    </td></tr>"""
        html += "\n  </table>"
    else:
        html += '  <div style="background:#1c1a17;border-radius:8px;border:1px solid #242018;padding:16px;text-align:center;color:#5a4f3f;font-size:13px;">All tasks done! 🎉</div>'
    html += "\n</td></tr>"

    # ── News Section ──
    valid_news = [n for n in news if "error" not in n]
    html += f"""
<tr><td style="padding:20px 28px 12px;">
  <div style="font-size:11px;font-weight:600;text-transform:uppercase;letter-spacing:1.5px;color:#e8943e;margin-bottom:12px;">📰 {news_topic.title() + ' News' if news_topic else 'Top Global News'}</div>
"""
    if valid_news:
        html += '  <table width="100%" cellpadding="0" cellspacing="0" style="background:#1c1a17;border-radius:8px;border:1px solid #242018;">'
        for i, article in enumerate(valid_news):
            border = "border-bottom:1px solid #242018;" if i < len(valid_news) - 1 else ""
            age_html = f' · <span style="color:#5a4f3f;">{article["age"]}</span>' if article.get("age") else ""
            html += f"""
    <tr><td style="padding:12px 16px;{border}">
      <div style="font-size:12px;font-weight:500;color:#f0ebe3;"><a href="{article.get('url','')}" style="color:#f0ebe3;text-decoration:none;">{article['title']}</a></div>
      <div style="font-size:11px;color:#5a4f3f;margin-top:3px;">{article.get('body','')}</div>
      <div style="font-size:10px;color:#e8943e;margin-top:4px;text-transform:uppercase;letter-spacing:0.5px;">{article.get('source','')}{age_html}</div>
    </td></tr>"""
        html += "\n  </table>"
    else:
        html += '  <div style="background:#1c1a17;border-radius:8px;border:1px solid #242018;padding:16px;text-align:center;color:#5a4f3f;font-size:13px;">Unable to load news.</div>'
    html += "\n</td></tr>"

    # ── Footer ──
    html += f"""
<tr><td style="padding:24px 28px;text-align:center;">
  <div style="font-size:11px;color:#5a4f3f;">Have a productive day! ✨</div>
  <div style="font-size:10px;color:#332e28;margin-top:6px;">Sent by Kafka AI · {date_str}</div>
</td></tr>

</table>
</td></tr>
</table>
</body>
</html>"""

    return html


# ── Send briefing email ──────────────────────────────────────────────────────

def send_briefing_email(to_email: str, news_topic: str = "") -> str:
    """
    Generate a beautifully formatted HTML morning briefing and send it via Gmail.

    Args:
        to_email: Recipient email address.
        news_topic: Optional news topic filter (default = "top global news").
    """
    if not to_email or "@" not in to_email:
        return "Briefing email error: invalid email address."

    try:
        now = datetime.now(TZ)
        subject = f"☀ Your Morning Briefing — {now.strftime('%A, %d %B')}"

        html_body = _build_briefing_html(news_topic=news_topic)

        # Build MIME message with HTML
        msg = MIMEMultipart("alternative")
        msg["to"] = to_email
        msg["subject"] = subject

        # Plain text fallback
        plain_text = morning_briefing(include_news=True, news_topic=news_topic)
        msg.attach(MIMEText(plain_text, "plain", "utf-8"))
        msg.attach(MIMEText(html_body, "html", "utf-8"))

        raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
        svc = get_service("gmail", "v1")
        svc.users().messages().send(userId="me", body={"raw": raw}).execute()

        return (
            f"✅ **Morning Briefing Sent!**\n"
            f"📧 To: {to_email}\n"
            f"📌 Subject: {subject}\n"
            f"📰 News topic: {news_topic or 'top global news'}\n\n"
            f"The briefing includes weather, calendar, emails, tasks, and news."
        )
    except Exception as e:
        return f"Briefing email error: {e}"
