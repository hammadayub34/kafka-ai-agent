"""
Tool registry — TOOLS schema, WRITE_TOOLS set, and execute_tool() dispatcher.

All tool definitions and their dispatch logic live here. To add a new tool:
  1. Import the implementation function
  2. Add its schema to TOOLS
  3. Add a handler in execute_tool()
"""

from app.tools.web_search    import web_search
from app.tools.memory        import (
    save_memory, recall_memory, list_saved_memories, memory_stats, delete_memory,
)
from app.tools.gmail_tool    import (
    fetch_emails, get_email_detail, send_email, reply_to_email,
    trash_email, mark_email_read, mark_email_unread, get_unread_count,
    search_emails,
)
from app.tools.calendar_tool import (
    fetch_calendar_events, create_calendar_event,
    update_calendar_event, delete_calendar_event,
)
from app.tools.drive_tool   import (
    list_drive_files, get_drive_file_info, create_drive_folder, share_drive_item,
)
from app.tools.docs_tool    import (
    list_docs, read_doc, create_doc, append_to_doc,
)
from app.tools.sheets_tool  import (
    list_sheets, read_sheet, write_to_sheet, append_sheet_rows, create_sheet,
)
from app.tools.people_tool  import (
    list_contacts, search_contacts, get_contact_detail, create_contact,
)
from app.tools.url_tool     import fetch_url, summarize_url
from app.tools.youtube_tool import youtube_search
from app.tools.code_tool    import run_code
from app.tools.tasks_tool   import (
    list_tasks, create_task, complete_task, delete_task, update_task, list_task_lists,
)
from app.tools.email_digest  import email_digest
from app.tools.meeting_prep  import meeting_prep
from app.tools.news_tool     import fetch_news
from app.tools.briefing_tool import morning_briefing, send_briefing_email
from app.tools.routines_tool import (
    create_routine, run_routine, list_routines, delete_routine,
)
from app.tools.followups_tool import scan_followups
from app.services.scheduler  import (
    schedule_action, list_scheduled_actions, delete_scheduled_action,
)


# ── Tools that modify state — require confirmation in CLI mode ────────────────

WRITE_TOOLS = {
    "send_reply", "send_email", "trash_email",
    "mark_email_read", "mark_email_unread",
    "create_event", "update_event", "delete_event",
    # Drive / Docs / Sheets / People write ops
    "create_folder", "share_item",
    "create_doc", "append_to_doc",
    "write_sheet", "append_rows", "create_sheet",
    "create_contact",
    # Tasks write ops
    "create_task", "update_task", "complete_task", "delete_task",
    # Routines write ops
    "create_routine", "delete_routine",
    # Briefing email
    "send_briefing_email",
}

# Tool result strings that indicate a failure — surface these clearly.
_ERROR_PREFIXES = (
    "error:", "calendar error:", "gmail error:", "calendar create error:",
    "calendar update error:", "calendar delete error:", "tool '", "unknown tool",
    "search error:", "no email found", "no upcoming event found",
    "drive error:", "drive create error:", "drive share error:",
    "docs read error:", "docs create error:", "docs append error:", "docs list error:",
    "sheets read error:", "sheets write error:", "sheets append error:",
    "sheets create error:", "sheets list error:",
    "contacts error:", "contacts search error:", "contact detail error:", "contact create error:",
    "url fetch error:", "youtube search error:", "code execution error:", "code error:",
    "tasks error:", "task error:", "task update error:", "task create error:",
    "task complete error:", "task delete error:", "task lists error:",
    "email digest error:", "meeting prep error:",
    "news error:", "briefing error:", "routine error:", "follow-up scan error:",
)


# ── Tool definitions ──────────────────────────────────────────────────────────

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "web_search",
            "description": (
                "Search the internet for current information: news, weather, stock prices, "
                "sports scores, product prices, or any real-time facts. "
                "Use when the user asks about anything that changes over time."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Clean optimized search query, no conversational words. Example: 'Islamabad weather today'",
                    },
                    "max_results": {"type": "integer", "description": "Number of results (default 5, max 10)."},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_emails",
            "description": (
                "Fetch emails from Gmail. Supports Gmail search syntax: "
                "'from:email@example.com', 'is:unread', 'subject:keyword', 'after:2024/01/01'. "
                "Leave query empty for recent inbox."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query":       {"type": "string",  "description": "Gmail search query. Empty = recent inbox."},
                    "max_results": {"type": "integer", "description": "Emails to return (1-10, default 5)."},
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_unread_count",
            "description": "Get count of unread emails in Gmail inbox.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_emails",
            "description": (
                "Search across all Gmail (not just inbox) using full-text search. "
                "Use when the user wants to find a specific email by keyword, topic, or sender."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query":       {"type": "string",  "description": "Gmail search query (supports Gmail syntax)."},
                    "max_results": {"type": "integer", "description": "Emails to return (1-10, default 5)."},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_email_thread",
            "description": (
                "Get full content (headers + body) of the latest email from a sender. "
                "MUST be called before send_reply -- always."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "sender_email": {"type": "string", "description": "Sender email address or name."},
                },
                "required": ["sender_email"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "send_reply",
            "description": "Send reply to email thread. Call get_email_thread first.",
            "parameters": {
                "type": "object",
                "properties": {
                    "sender_email": {"type": "string", "description": "Email to reply to."},
                    "body":         {"type": "string", "description": "Full reply body text."},
                },
                "required": ["sender_email", "body"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "send_email",
            "description": "Compose and send a new email.",
            "parameters": {
                "type": "object",
                "properties": {
                    "to":      {"type": "string", "description": "Recipient email address."},
                    "subject": {"type": "string", "description": "Email subject line."},
                    "body":    {"type": "string", "description": "Email body text."},
                    "cc":      {"type": "string", "description": "CC addresses, comma-separated (optional)."},
                },
                "required": ["to", "subject", "body"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "trash_email",
            "description": "Move email from a sender to Gmail trash.",
            "parameters": {
                "type": "object",
                "properties": {
                    "sender_email": {"type": "string", "description": "Sender email or name."},
                },
                "required": ["sender_email"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "mark_email_read",
            "description": "Mark emails from a sender as read.",
            "parameters": {
                "type": "object",
                "properties": {
                    "sender_email": {"type": "string", "description": "Sender email or name."},
                },
                "required": ["sender_email"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "mark_email_unread",
            "description": "Mark latest email from a sender as unread.",
            "parameters": {
                "type": "object",
                "properties": {
                    "sender_email": {"type": "string", "description": "Sender email or name."},
                },
                "required": ["sender_email"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_calendar",
            "description": "Fetch upcoming events from Google Calendar.",
            "parameters": {
                "type": "object",
                "properties": {
                    "max_results": {"type": "integer", "description": "Events to return (default 10, max 20)."},
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_event",
            "description": (
                "Create a Google Calendar event. "
                "Datetimes MUST be ISO 8601: e.g. 2026-03-16T14:00:00. "
                "If end not given, set end = start + 1 hour. "
                "Set add_meet=true to attach a Google Meet video call link."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "summary":     {"type": "string", "description": "Event title. Example: 'Team Sync with Alex'"},
                    "start":       {"type": "string", "description": "Start datetime ISO 8601. Example: 2026-03-16T09:00:00"},
                    "end":         {"type": "string", "description": "End datetime ISO 8601. Default: start + 1 hour."},
                    "description": {"type": "string", "description": "Agenda or notes (optional)."},
                    "location":    {"type": "string", "description": "Location or meeting link (optional)."},
                    "attendees":   {"type": "string", "description": "Comma-separated attendee emails (optional). A Google Meet link is auto-attached when attendees are present."},
                    "add_meet":    {"type": "boolean", "description": "Set to true to attach a Google Meet video link even without attendees (optional, default false)."},
                },
                "required": ["summary", "start", "end"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "update_event",
            "description": "Update or reschedule an existing Google Calendar event found by title. Can also add attendees and Google Meet link.",
            "parameters": {
                "type": "object",
                "properties": {
                    "search_term":     {"type": "string", "description": "Part of event title to find it."},
                    "new_summary":     {"type": "string", "description": "New title (optional)."},
                    "new_start":       {"type": "string", "description": "New start ISO 8601 (optional)."},
                    "new_end":         {"type": "string", "description": "New end ISO 8601 (optional)."},
                    "new_description": {"type": "string", "description": "New description (optional)."},
                    "new_location":    {"type": "string", "description": "New location (optional)."},
                    "new_attendees":   {"type": "string", "description": "Comma-separated emails to add as attendees (optional)."},
                    "add_meet":        {"type": "boolean", "description": "Set to true to add a Google Meet video link (optional, default false)."},
                },
                "required": ["search_term"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "delete_event",
            "description": "Delete a Google Calendar event by title search.",
            "parameters": {
                "type": "object",
                "properties": {
                    "search_term": {"type": "string", "description": "Part of event title. Example: 'Team Sync'"},
                },
                "required": ["search_term"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "save_memory",
            "description": (
                "Explicitly save a fact, user preference, or task to long-term memory. "
                "Use when the user says 'remember that...', 'note that...', 'save this...', "
                "or shares a preference / important detail they want recalled later."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "content":  {"type": "string", "description": "The fact or preference to remember."},
                    "category": {
                        "type": "string",
                        "enum": ["fact", "preference", "task", "other"],
                        "description": "Category: 'fact' (general info), 'preference' (user likes/dislikes), 'task' (to-do), 'other'.",
                    },
                    "label": {"type": "string", "description": "Short descriptive label for this memory (optional)."},
                },
                "required": ["content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "recall_memory",
            "description": (
                "Search long-term memory for relevant facts, preferences, or past conversations. "
                "Use when the user asks 'do you remember...', 'what did I say about...', "
                "'recall...', or when context from past conversations would help."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "What to search for in memory."},
                    "n":     {"type": "integer", "description": "Number of results (default 5)."},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_memories",
            "description": (
                "List all explicitly saved memories (facts, preferences, tasks). "
                "Use when the user asks 'what have you saved?', 'show my memories', etc."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "category_filter": {
                        "type": "string",
                        "description": "Filter by category: 'fact', 'preference', 'task', 'other'. Leave empty for all.",
                    },
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "memory_stats",
            "description": (
                "Show an overview of what's stored in memory: total conversations indexed, "
                "saved facts/preferences/tasks, and recent activity."
            ),
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "delete_memory",
            "description": (
                "Delete a specific saved memory (fact, preference, or task) by its label or content. "
                "Use when the user says 'forget that', 'delete memory about X', 'remove preference for Y'."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "label_or_query": {
                        "type": "string",
                        "description": "The label or description of the memory to delete, e.g. 'language preference' or 'project deadline'.",
                    },
                },
                "required": ["label_or_query"],
            },
        },
    },

    # ── Google Drive ─────────────────────────────────────────────────────────
    {
        "type": "function",
        "function": {
            "name": "list_files",
            "description": (
                "List or search files in Google Drive. Use for 'show my files', 'find X in drive', "
                "'my documents', 'list spreadsheets', etc."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query":       {"type": "string",  "description": "Name search term (optional)."},
                    "mime_type":   {"type": "string",  "description": "Filter: 'doc', 'sheet', 'folder', 'pdf' (optional)."},
                    "max_results": {"type": "integer", "description": "Max files to return (default 10)."},
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "file_info",
            "description": "Get detailed metadata (size, owner, modified date, sharing) for a specific Drive file or folder.",
            "parameters": {
                "type": "object",
                "properties": {
                    "identifier": {"type": "string", "description": "File name, ID, or Google Drive URL."},
                },
                "required": ["identifier"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_folder",
            "description": "Create a new folder in Google Drive.",
            "parameters": {
                "type": "object",
                "properties": {
                    "name":      {"type": "string", "description": "Folder name."},
                    "parent_id": {"type": "string", "description": "Parent folder ID (optional, omit for root)."},
                },
                "required": ["name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "share_item",
            "description": "Share a Google Drive file or folder with a specific person.",
            "parameters": {
                "type": "object",
                "properties": {
                    "identifier": {"type": "string", "description": "File/folder name, ID, or URL."},
                    "email":      {"type": "string", "description": "Email address of the person to share with."},
                    "role":       {"type": "string", "description": "Permission role: 'reader', 'commenter', 'writer', or 'owner'. Default: reader."},
                },
                "required": ["identifier", "email"],
            },
        },
    },

    # ── Google Docs ──────────────────────────────────────────────────────────
    {
        "type": "function",
        "function": {
            "name": "list_docs",
            "description": "List recent Google Docs from Drive.",
            "parameters": {
                "type": "object",
                "properties": {
                    "max_results": {"type": "integer", "description": "Max docs to return (default 10)."},
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_doc",
            "description": "Read the full text content of a Google Doc.",
            "parameters": {
                "type": "object",
                "properties": {
                    "identifier": {"type": "string", "description": "Doc name, ID, or URL."},
                },
                "required": ["identifier"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_doc",
            "description": "Create a new Google Doc with optional initial content.",
            "parameters": {
                "type": "object",
                "properties": {
                    "title":   {"type": "string", "description": "Document title."},
                    "content": {"type": "string", "description": "Initial text content (optional)."},
                },
                "required": ["title"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "append_to_doc",
            "description": "Append text to the end of an existing Google Doc.",
            "parameters": {
                "type": "object",
                "properties": {
                    "identifier": {"type": "string", "description": "Doc name, ID, or URL."},
                    "text":       {"type": "string", "description": "Text to append."},
                },
                "required": ["identifier", "text"],
            },
        },
    },

    # ── Google Sheets ────────────────────────────────────────────────────────
    {
        "type": "function",
        "function": {
            "name": "list_sheets",
            "description": "List recent Google Sheets (spreadsheets) from Drive.",
            "parameters": {
                "type": "object",
                "properties": {
                    "max_results": {"type": "integer", "description": "Max sheets to return (default 10)."},
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_sheet",
            "description": "Read data from a Google Sheet. Returns rows as a formatted table.",
            "parameters": {
                "type": "object",
                "properties": {
                    "identifier": {"type": "string", "description": "Sheet name, ID, or URL."},
                    "range_str":  {"type": "string", "description": "A1 notation range, e.g. 'Sheet1!A1:D20'. Omit for full first sheet."},
                },
                "required": ["identifier"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "write_sheet",
            "description": "Write data to a specific range in a Google Sheet.",
            "parameters": {
                "type": "object",
                "properties": {
                    "identifier": {"type": "string", "description": "Sheet name, ID, or URL."},
                    "range_str":  {"type": "string", "description": "A1 notation range, e.g. 'Sheet1!A1'."},
                    "rows_json":  {"type": "string", "description": "JSON array-of-arrays, e.g. [[\"Name\",\"Email\"],[\"Alice\",\"a@b.com\"]]."},
                },
                "required": ["identifier", "range_str", "rows_json"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "append_rows",
            "description": "Append rows to the end of a Google Sheet.",
            "parameters": {
                "type": "object",
                "properties": {
                    "identifier": {"type": "string", "description": "Sheet name, ID, or URL."},
                    "rows_json":  {"type": "string", "description": "JSON array-of-arrays to append."},
                },
                "required": ["identifier", "rows_json"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_sheet",
            "description": "Create a new blank Google Spreadsheet.",
            "parameters": {
                "type": "object",
                "properties": {
                    "title": {"type": "string", "description": "Spreadsheet title."},
                },
                "required": ["title"],
            },
        },
    },

    # ── Google People / Contacts ─────────────────────────────────────────────
    {
        "type": "function",
        "function": {
            "name": "list_contacts",
            "description": "List contacts from Google Contacts.",
            "parameters": {
                "type": "object",
                "properties": {
                    "max_results": {"type": "integer", "description": "Max contacts to return (default 20)."},
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_contacts",
            "description": "Search Google Contacts by name, email, or phone.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query":       {"type": "string",  "description": "Name, email, or phone to search for."},
                    "max_results": {"type": "integer", "description": "Max results (default 5)."},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "contact_detail",
            "description": "Get full contact details (email, phone, organization, etc.) for a specific person.",
            "parameters": {
                "type": "object",
                "properties": {
                    "name_or_email": {"type": "string", "description": "Name or email of the contact."},
                },
                "required": ["name_or_email"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_contact",
            "description": "Create a new contact in Google Contacts.",
            "parameters": {
                "type": "object",
                "properties": {
                    "given_name":   {"type": "string", "description": "First name."},
                    "family_name":  {"type": "string", "description": "Last name (optional)."},
                    "email":        {"type": "string", "description": "Email address (optional)."},
                    "phone":        {"type": "string", "description": "Phone number (optional)."},
                    "organization": {"type": "string", "description": "Company/organization (optional)."},
                    "job_title":    {"type": "string", "description": "Job title (optional)."},
                },
                "required": ["given_name"],
            },
        },
    },

    # ── URL Reader ─────────────────────────────────────────────────────────────
    {
        "type": "function",
        "function": {
            "name": "fetch_url",
            "description": "Fetch and extract text content from a URL / web page. Returns page title and text.",
            "parameters": {
                "type": "object",
                "properties": {
                    "url":       {"type": "string", "description": "Full URL to fetch (include https://)."},
                    "max_chars": {"type": "integer", "description": "Max characters to return (default 5000)."},
                },
                "required": ["url"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "summarize_url",
            "description": "Fetch a URL and return its full content for summarization.",
            "parameters": {
                "type": "object",
                "properties": {
                    "url": {"type": "string", "description": "Full URL to fetch and summarize."},
                },
                "required": ["url"],
            },
        },
    },

    # ── YouTube ────────────────────────────────────────────────────────────────
    {
        "type": "function",
        "function": {
            "name": "youtube_search",
            "description": "Search YouTube for videos. Returns titles, channels, durations, and links.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query":       {"type": "string",  "description": "YouTube search query."},
                    "max_results": {"type": "integer", "description": "Number of results (default 5)."},
                },
                "required": ["query"],
            },
        },
    },

    # ── Code Execution ─────────────────────────────────────────────────────────
    {
        "type": "function",
        "function": {
            "name": "run_code",
            "description": "Execute Python code in a sandboxed environment. Returns stdout/stderr. Use for math, data processing, quick scripts.",
            "parameters": {
                "type": "object",
                "properties": {
                    "code":    {"type": "string",  "description": "Python code to execute."},
                    "timeout": {"type": "integer", "description": "Max execution time in seconds (default 10, max 30)."},
                },
                "required": ["code"],
            },
        },
    },

    # ── Google Tasks ───────────────────────────────────────────────────────────
    {
        "type": "function",
        "function": {
            "name": "list_tasks",
            "description": "List tasks from Google Tasks. Shows pending tasks (with overdue highlighting) and completed tasks, sorted by due date.",
            "parameters": {
                "type": "object",
                "properties": {
                    "tasklist":       {"type": "string",  "description": "Task list ID or 'default' for the primary list."},
                    "max_results":    {"type": "integer", "description": "Max tasks to return (default 20)."},
                    "show_completed": {"type": "boolean", "description": "Whether to include completed tasks (default true)."},
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_task",
            "description": "Create a new task in Google Tasks with optional due date and notes.",
            "parameters": {
                "type": "object",
                "properties": {
                    "title": {"type": "string", "description": "Task title (required)."},
                    "notes": {"type": "string", "description": "Task notes or description (optional)."},
                    "due":   {"type": "string", "description": "Due date in YYYY-MM-DD format, e.g. 2026-04-15 (optional)."},
                },
                "required": ["title"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "update_task",
            "description": "Update an existing task's title, notes, or due date. Finds the task by partial title match.",
            "parameters": {
                "type": "object",
                "properties": {
                    "title_search": {"type": "string", "description": "Current title or partial title to find the task (case-insensitive)."},
                    "new_title":    {"type": "string", "description": "New title for the task (optional)."},
                    "new_notes":    {"type": "string", "description": "New notes/description (optional)."},
                    "new_due":      {"type": "string", "description": "New due date in YYYY-MM-DD format (optional)."},
                },
                "required": ["title_search"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "complete_task",
            "description": "Mark a task as completed in Google Tasks. Finds by partial title match.",
            "parameters": {
                "type": "object",
                "properties": {
                    "title_search": {"type": "string", "description": "Title or partial title of the task to complete (case-insensitive)."},
                },
                "required": ["title_search"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "delete_task",
            "description": "Delete a task from Google Tasks. Finds by partial title match.",
            "parameters": {
                "type": "object",
                "properties": {
                    "title_search": {"type": "string", "description": "Title or partial title of the task to delete (case-insensitive)."},
                },
                "required": ["title_search"],
            },
        },
    },

    # ── Email Digest ──────────────────────────────────────────────────────────
    {
        "type": "function",
        "function": {
            "name": "email_digest",
            "description": "Get a structured digest of unread emails, prioritized by urgency keywords.",
            "parameters": {
                "type": "object",
                "properties": {
                    "max_results": {"type": "integer", "description": "Max emails to include (default 15)."},
                },
                "required": [],
            },
        },
    },

    # ── Meeting Prep ──────────────────────────────────────────────────────────
    {
        "type": "function",
        "function": {
            "name": "meeting_prep",
            "description": "Prepare a brief for your next meeting: attendees, agenda, related emails, contact details.",
            "parameters": {
                "type": "object",
                "properties": {
                    "search_term": {"type": "string", "description": "Meeting title to search for (empty = next upcoming meeting)."},
                },
                "required": [],
            },
        },
    },

    # ── News ─────────────────────────────────────────────────────────────────────
    {
        "type": "function",
        "function": {
            "name": "fetch_news",
            "description": (
                "Fetch latest news articles on a topic. Returns formatted news cards with headlines, "
                "sources, and summaries. Use for 'latest news about X', 'top headlines', 'what's happening in Y'."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "topic":       {"type": "string",  "description": "News topic or search query. Empty = top headlines."},
                    "max_results": {"type": "integer", "description": "Number of articles (default 8, max 15)."},
                },
                "required": [],
            },
        },
    },

    # ── Morning Briefing ────────────────────────────────────────────────────────
    {
        "type": "function",
        "function": {
            "name": "morning_briefing",
            "description": (
                "Generate a complete morning briefing: weather, email digest, calendar events, "
                "tasks, and news headlines in one summary. Use for 'good morning', 'morning briefing', "
                "'start my day', 'daily summary'."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "include_news": {"type": "boolean", "description": "Include news headlines (default true)."},
                    "news_topic":   {"type": "string",  "description": "Specific news topic (optional, default = top stories)."},
                },
                "required": [],
            },
        },
    },

    # ── Send Briefing Email ─────────────────────────────────────────────────────
    {
        "type": "function",
        "function": {
            "name": "send_briefing_email",
            "description": (
                "Generate a beautiful HTML morning briefing (weather, emails, calendar, tasks, news) "
                "and send it to the user's email. Do NOT ask for an email address — the system "
                "automatically uses the email configured in settings. Use for 'email me my briefing', "
                "'send morning briefing to my email'."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "to_email":   {"type": "string", "description": "Recipient email (optional — leave empty to use saved email from settings)."},
                    "news_topic": {"type": "string", "description": "News topic (optional, default = top global news)."},
                },
                "required": [],
            },
        },
    },

    # ── Custom Routines ──────────────────────────────────────────────────────────
    {
        "type": "function",
        "function": {
            "name": "create_routine",
            "description": (
                "Create a custom automation routine — a named sequence of tool calls that "
                "can be executed with one command. Each step has a tool name and args."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "name":       {"type": "string", "description": "Routine name (e.g., 'morning routine', 'end of day')."},
                    "steps_json": {
                        "type": "string",
                        "description": (
                            "JSON array of steps. Each step: {\"tool\": \"tool_name\", \"args\": {...}, \"label\": \"description\"}. "
                            "Example: [{\"label\":\"Email digest\",\"tool\":\"email_digest\",\"args\":{}},{\"label\":\"Calendar\",\"tool\":\"read_calendar\",\"args\":{}}]"
                        ),
                    },
                },
                "required": ["name", "steps_json"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_routine",
            "description": "Run a saved custom routine by name. Executes all steps in sequence.",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Name of the routine to run."},
                },
                "required": ["name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_routines",
            "description": "List all saved custom routines with their steps.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "delete_routine",
            "description": "Delete a saved custom routine by name.",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Name of the routine to delete."},
                },
                "required": ["name"],
            },
        },
    },

    # ── Smart Follow-ups ─────────────────────────────────────────────────────────
    {
        "type": "function",
        "function": {
            "name": "scan_followups",
            "description": (
                "Scan recent emails for follow-up commitments and action requests. "
                "Detects 'I'll do X by Friday', 'please send me', 'action required', etc. "
                "Use for 'check my follow-ups', 'what have I committed to', 'any action items'."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "max_emails": {"type": "integer", "description": "Max emails to scan per folder (default 10, max 20)."},
                },
                "required": [],
            },
        },
    },

    # ── Scheduled Actions ──────────────────────────────────────────────────────
    {
        "type": "function",
        "function": {
            "name": "schedule_action",
            "description": "Schedule a recurring action (email digest, calendar check, or custom reminder). Uses cron syntax.",
            "parameters": {
                "type": "object",
                "properties": {
                    "description":     {"type": "string", "description": "Human-readable description of the scheduled action."},
                    "cron_expression": {"type": "string", "description": "Cron expression (minute hour day month weekday). E.g. '0 9 * * 1' for every Monday 9am."},
                    "action_type":     {"type": "string", "description": "One of: email_digest, calendar_check, custom_message"},
                    "action_args":     {"type": "object", "description": "Arguments for the action (e.g. {\"message\": \"Check emails\"})."},
                },
                "required": ["description", "cron_expression", "action_type"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_scheduled_actions",
            "description": "List all scheduled recurring actions with their cron schedules and next run times.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "delete_scheduled_action",
            "description": "Delete a scheduled recurring action by its job ID.",
            "parameters": {
                "type": "object",
                "properties": {
                    "job_id": {"type": "string", "description": "ID of the scheduled job to delete."},
                },
                "required": ["job_id"],
            },
        },
    },
]

_TOOL_NAMES = {t["function"]["name"] for t in TOOLS}


# ── Tool executor ──────────────────────────────────────────────────────────────

# Tools that require Google OAuth connection
_GOOGLE_TOOLS = {
    "read_emails", "search_emails", "get_unread_count", "get_email_thread",
    "send_reply", "send_email", "trash_email", "mark_email_read", "mark_email_unread",
    "read_calendar", "create_event", "update_event", "delete_event",
    "list_files", "file_info", "create_folder", "share_item",
    "list_docs", "read_doc", "create_doc", "append_to_doc",
    "list_sheets", "read_sheet", "write_sheet", "append_rows", "create_sheet",
    "list_contacts", "search_contacts", "contact_detail", "create_contact",
    "list_tasks", "create_task", "update_task", "complete_task", "delete_task",
    "email_digest", "meeting_prep", "morning_briefing", "send_briefing_email",
    "scan_followups",
}


_PRO_ONLY_TOOLS = {
    "create_routine", "run_routine", "list_routines", "delete_routine",
    "schedule_action", "list_scheduled_actions", "delete_scheduled_action",
}


def execute_tool(name: str, args: dict, user_id: str = "") -> str:
    # Check tool usage limits for free plan users
    from app.core.user_context import get_current_user_sync
    from app.core.usage import check_and_increment_tool_sync
    current_user = get_current_user_sync()
    if current_user:
        # Pro-only tools blocked for free users
        if name in _PRO_ONLY_TOOLS and current_user.get("plan", "free") != "pro":
            return "⚠ This feature requires the Pro plan. Upgrade at /plans to use routines and scheduled actions."

        # Atomic check + increment — no TOCTOU between concurrent calls.
        limit_msg = check_and_increment_tool_sync(current_user)
        if limit_msg:
            return f"⚠ {limit_msg}"

    # Catch Google auth failures for Google-dependent tools so the user sees
    # a clear "reconnect" message instead of a raw Google SDK exception.
    from app.core.google_auth import GoogleNotConnectedError, _invalidate_token
    from google.auth.exceptions import RefreshError
    if name in _GOOGLE_TOOLS:
        try:
            return _execute_tool_inner(name, args, user_id)
        except GoogleNotConnectedError as e:
            return f"⚠ {e}"
        except RefreshError as e:
            # Lazy refresh inside googleapiclient hit invalid_grant — same
            # remediation as the proactive path: wipe the token, ask user
            # to reconnect.
            if current_user:
                _invalidate_token(current_user)
            return (
                "⚠ Google session expired or was revoked "
                f"({str(e)[:120]}). Please reconnect your Google account in Settings."
            )
        except Exception as e:
            # Some Google libraries wrap RefreshError inside generic exceptions
            # whose string contains "invalid_grant" — catch that pattern too.
            msg = str(e).lower()
            if "invalid_grant" in msg or "invalidgrant" in msg or "token has been expired" in msg:
                if current_user:
                    _invalidate_token(current_user)
                return (
                    "⚠ Google session expired or was revoked. "
                    "Please reconnect your Google account in Settings."
                )
            raise
    return _execute_tool_inner(name, args, user_id)


def _execute_tool_inner(name: str, args: dict, user_id: str = "") -> str:
    if name == "web_search":
        return web_search(args.get("query", ""), max_results=int(args.get("max_results", 5)))

    if name == "read_emails":
        return fetch_emails(max_results=int(args.get("max_results", 5)), query=args.get("query", ""))

    if name == "search_emails":
        return search_emails(args.get("query", ""), max_results=int(args.get("max_results", 5)))

    if name == "get_unread_count":
        return get_unread_count()

    if name == "get_email_thread":
        email = get_email_detail(args.get("sender_email", ""))
        if "error" in email:
            return email["error"]
        return (
            f"From:    {email['from']}\n"
            f"To:      {email['to']}\n"
            f"Date:    {email['date']}\n"
            f"Subject: {email['subject']}\n"
            f"Body:\n{email.get('body') or email.get('snippet', '')}"
        )

    if name == "send_reply":
        email = get_email_detail(args.get("sender_email", ""))
        if "error" in email:
            return email["error"]
        return reply_to_email(email, args.get("body", ""))

    if name == "send_email":
        return send_email(
            args.get("to", ""), args.get("subject", "No Subject"),
            args.get("body", ""), args.get("cc", ""),
        )

    if name == "trash_email":        return trash_email(args.get("sender_email", ""))
    if name == "mark_email_read":    return mark_email_read(args.get("sender_email", ""))
    if name == "mark_email_unread":  return mark_email_unread(args.get("sender_email", ""))

    if name == "read_calendar":
        return fetch_calendar_events(max_results=int(args.get("max_results", 10)))

    if name == "create_event":
        add_meet = args.get("add_meet", False)
        if isinstance(add_meet, str):
            add_meet = add_meet.lower() in ("true", "1", "yes")
        return create_calendar_event(
            args.get("summary", ""), args.get("start", ""), args.get("end", ""),
            args.get("description", ""), args.get("location", ""), args.get("attendees", ""),
            add_meet=add_meet,
        )

    if name == "update_event":
        add_meet = args.get("add_meet", False)
        if isinstance(add_meet, str):
            add_meet = add_meet.lower() in ("true", "1", "yes")
        return update_calendar_event(
            args.get("search_term", ""), args.get("new_summary", ""),
            args.get("new_start", ""),   args.get("new_end", ""),
            args.get("new_description", ""), args.get("new_location", ""),
            args.get("new_attendees", ""), add_meet=add_meet,
        )

    if name == "delete_event":
        return delete_calendar_event(args.get("search_term", ""))

    if name == "save_memory":
        return save_memory(
            user_id,
            args.get("content", ""),
            args.get("category", "fact"),
            args.get("label", ""),
        )

    if name == "recall_memory":
        return recall_memory(user_id, args.get("query", ""), n=int(args.get("n", 5)))

    if name == "list_memories":
        return list_saved_memories(user_id, args.get("category_filter", ""))

    if name == "memory_stats":
        return memory_stats(user_id)

    if name == "delete_memory":
        return delete_memory(user_id, args.get("label_or_query", ""))

    # ── Drive ──────────────────────────────────────────────────────────────────
    if name == "list_files":
        return list_drive_files(
            args.get("query", ""), args.get("mime_type", ""),
            int(args.get("max_results", 10)),
        )
    if name == "file_info":
        return get_drive_file_info(args.get("identifier", ""))
    if name == "create_folder":
        return create_drive_folder(args.get("name", ""), args.get("parent_id", ""))
    if name == "share_item":
        return share_drive_item(
            args.get("identifier", ""), args.get("email", ""), args.get("role", "reader"),
        )

    # ── Docs ───────────────────────────────────────────────────────────────────
    if name == "list_docs":
        return list_docs(int(args.get("max_results", 10)))
    if name == "read_doc":
        return read_doc(args.get("identifier", ""))
    if name == "create_doc":
        return create_doc(args.get("title", ""), args.get("content", ""))
    if name == "append_to_doc":
        return append_to_doc(args.get("identifier", ""), args.get("text", ""))

    # ── Sheets ─────────────────────────────────────────────────────────────────
    if name == "list_sheets":
        return list_sheets(int(args.get("max_results", 10)))
    if name == "read_sheet":
        return read_sheet(args.get("identifier", ""), args.get("range_str", ""))
    if name == "write_sheet":
        return write_to_sheet(
            args.get("identifier", ""), args.get("range_str", ""), args.get("rows_json", "[]"),
        )
    if name == "append_rows":
        return append_sheet_rows(args.get("identifier", ""), args.get("rows_json", "[]"))
    if name == "create_sheet":
        return create_sheet(args.get("title", ""))

    # ── People ─────────────────────────────────────────────────────────────────
    if name == "list_contacts":
        return list_contacts(int(args.get("max_results", 20)))
    if name == "search_contacts":
        return search_contacts(args.get("query", ""), int(args.get("max_results", 5)))
    if name == "contact_detail":
        return get_contact_detail(args.get("name_or_email", ""))
    if name == "create_contact":
        return create_contact(
            args.get("given_name", ""), args.get("family_name", ""),
            args.get("email", ""), args.get("phone", ""),
            args.get("organization", ""), args.get("job_title", ""),
        )

    # ── URL Reader ─────────────────────────────────────────────────────────────
    if name == "fetch_url":
        return fetch_url(args.get("url", ""), int(args.get("max_chars", 5000)))
    if name == "summarize_url":
        return summarize_url(args.get("url", ""))

    # ── YouTube ──────────────────────────────────────────────────────────────
    if name == "youtube_search":
        return youtube_search(args.get("query", ""), int(args.get("max_results", 5)))

    # ── Code Execution ───────────────────────────────────────────────────────
    if name == "run_code":
        return run_code(args.get("code", ""), int(args.get("timeout", 10)))

    # ── Tasks ────────────────────────────────────────────────────────────────
    if name == "list_tasks":
        show_completed = args.get("show_completed", True)
        if isinstance(show_completed, str):
            show_completed = show_completed.lower() in ("true", "1", "yes")
        return list_tasks(args.get("tasklist", "default"), int(args.get("max_results", 20)), show_completed)
    if name == "create_task":
        return create_task(args.get("title", ""), args.get("notes", ""), args.get("due", ""))
    if name == "update_task":
        return update_task(
            args.get("title_search", ""), args.get("new_title", ""),
            args.get("new_notes", ""), args.get("new_due", ""),
        )
    if name == "complete_task":
        return complete_task(args.get("title_search", ""))
    if name == "delete_task":
        return delete_task(args.get("title_search", ""))

    # ── Email Digest ─────────────────────────────────────────────────────────
    if name == "email_digest":
        return email_digest(int(args.get("max_results", 15)))

    # ── Meeting Prep ─────────────────────────────────────────────────────────
    if name == "meeting_prep":
        return meeting_prep(args.get("search_term", ""))

    # ── News ─────────────────────────────────────────────────────────────────
    if name == "fetch_news":
        return fetch_news(args.get("topic", ""), int(args.get("max_results", 8)))

    # ── Morning Briefing ─────────────────────────────────────────────────────
    if name == "morning_briefing":
        include_news = args.get("include_news", True)
        if isinstance(include_news, str):
            include_news = include_news.lower() in ("true", "1", "yes")
        return morning_briefing(include_news=include_news, news_topic=args.get("news_topic", ""))

    if name == "send_briefing_email":
        # Always prefer the user's saved briefing email from settings
        from app.core.user_context import get_current_user_sync
        u = get_current_user_sync()
        to_email = (u.get("briefing_email", "") if u else "") or args.get("to_email", "")
        if not to_email:
            return "⚠ No email address provided. Set your briefing email in Settings, or specify one."
        return send_briefing_email(to_email, args.get("news_topic", ""))

    # ── Routines ─────────────────────────────────────────────────────────────
    if name == "create_routine":
        return create_routine(args.get("name", ""), args.get("steps_json", "[]"))
    if name == "run_routine":
        return run_routine(args.get("name", ""))
    if name == "list_routines":
        return list_routines()
    if name == "delete_routine":
        return delete_routine(args.get("name", ""))

    # ── Follow-ups ───────────────────────────────────────────────────────────
    if name == "scan_followups":
        return scan_followups(int(args.get("max_emails", 10)))

    # ── Scheduler ────────────────────────────────────────────────────────────
    if name == "schedule_action":
        action_args = args.get("action_args", {})
        if isinstance(action_args, str):
            import json as _json
            try:
                action_args = _json.loads(action_args)
            except (_json.JSONDecodeError, ValueError):
                action_args = {}
        return schedule_action(
            args.get("description", ""), args.get("cron_expression", ""),
            args.get("action_type", "custom_message"), action_args,
        )
    if name == "list_scheduled_actions":
        return list_scheduled_actions()
    if name == "delete_scheduled_action":
        return delete_scheduled_action(args.get("job_id", ""))

    return f"Unknown tool: '{name}'"


# ── Category grouping (used to auto-generate system prompt tool listing) ─────

TOOL_CATEGORIES: list[tuple[str, list[str]]] = [
    ("GMAIL", [
        "read_emails", "search_emails", "get_email_thread", "get_unread_count",
        "send_reply", "send_email", "trash_email", "mark_email_read", "mark_email_unread",
        "email_digest",
    ]),
    ("CALENDAR", ["read_calendar", "create_event", "update_event", "delete_event", "meeting_prep"]),
    ("WEB", ["web_search", "fetch_url", "summarize_url", "youtube_search"]),
    ("TASKS", ["list_tasks", "create_task", "update_task", "complete_task", "delete_task"]),
    ("DRIVE", ["list_files", "file_info", "create_folder", "share_item"]),
    ("DOCS", ["list_docs", "read_doc", "create_doc", "append_to_doc"]),
    ("SHEETS", ["list_sheets", "read_sheet", "write_sheet", "append_rows", "create_sheet"]),
    ("CONTACTS", ["list_contacts", "search_contacts", "contact_detail", "create_contact"]),
    ("MEMORY", ["save_memory", "recall_memory", "list_memories", "memory_stats", "delete_memory"]),
    ("CODE", ["run_code"]),
    ("NEWS", ["fetch_news"]),
    ("BRIEFING", ["morning_briefing", "send_briefing_email"]),
    ("ROUTINES", ["create_routine", "run_routine", "list_routines", "delete_routine"]),
    ("FOLLOW-UPS", ["scan_followups"]),
    ("SCHEDULER", ["schedule_action", "list_scheduled_actions", "delete_scheduled_action"]),
]
