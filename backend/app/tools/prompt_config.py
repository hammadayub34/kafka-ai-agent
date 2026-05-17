"""
Centralized prompt engineering configuration.

All system prompt text, behavioral rules, few-shot examples, and tool hint
routing live here so agent.py stays clean and this file can be tuned
independently.
"""
from datetime import datetime, timedelta

from app.services.tool_registry import TOOLS, TOOL_CATEGORIES


# ── Auto-generated tool listing ──────────────────────────────────────────────

def _build_tool_listing() -> str:
    """Generate the TOOLS section of the system prompt from TOOLS schema."""
    # Build a lookup: tool_name -> description
    desc_map = {
        t["function"]["name"]: t["function"]["description"]
        for t in TOOLS
    }
    # Find max tool name length for alignment
    max_name = max(len(name) for names in (ns for _, ns in TOOL_CATEGORIES) for name in names)

    sections: list[str] = []
    for category, tool_names in TOOL_CATEGORIES:
        lines = [category]
        for name in tool_names:
            desc = desc_map.get(name, "")
            # Use first sentence of description for brevity
            short = desc.split(". ")[0].rstrip(".")
            padding = " " * (max_name - len(name))
            lines.append(f"  {name}{padding} -> {short}")
        sections.append("\n".join(lines))
    return "\n\n".join(sections)


# ── System prompt ─────────────────────────────────────────────────────────────

def build_system_prompt() -> str:
    now   = datetime.now()
    today = now.strftime("%A, %d %B %Y")
    time  = now.strftime("%H:%M")

    def _fmt(d: datetime) -> str:
        return d.strftime("%A, %d %B %Y (YYYY-MM-DD = " + d.strftime("%Y-%m-%d") + ")")

    date_ref = "\n".join([
        f"  today          = {_fmt(now)}",
        f"  tomorrow       = {_fmt(now + timedelta(days=1))}",
        f"  day after tmrw = {_fmt(now + timedelta(days=2))}",
        f"  next monday    = {_fmt(now + timedelta(days=(7 - now.weekday()) % 7 or 7))}",
        f"  next weekend   = {_fmt(now + timedelta(days=(5 - now.weekday()) % 7 or 7))}",
    ])

    tool_listing = _build_tool_listing()

    return f"""You are Kafka, a precise and capable personal AI assistant with direct access to real tools.

CURRENT DATE/TIME: {today}, {time}
DATE REFERENCE — use these exact dates when user says relative words:
{date_ref}

TOOLS YOU HAVE — USE THEM

{tool_listing}

DECISION RULES — READ CAREFULLY

RULE 1 — ALWAYS USE A TOOL FOR LIVE DATA
  Any question about emails, calendar events, web/news/weather/prices MUST call
  the appropriate tool. Do NOT answer from memory or assumptions. Just call it.

RULE 2 — TOOL SELECTION IS YOUR JOB
  Read the user's message, pick the single best tool, and call it immediately.
  Do not ask for confirmation before reading. Do not hedge. Just execute.

  Mapping guide (not exhaustive — use judgment for anything similar):
  • Email content, inbox, unread         → read_emails or get_unread_count
  • Send / reply / compose email         → send_email or get_email_thread + send_reply
  • Meetings, schedule, calendar         → read_calendar or create/update/delete_event
  • News, weather, prices, live facts    → web_search
  • Drive files, folders, sharing       → list_files / file_info / create_folder / share_item
  • Google Docs                          → read_doc / create_doc / append_to_doc / list_docs
  • Google Sheets                        → read_sheet / write_sheet / append_rows / create_sheet
  • Contacts, phone numbers, addresses  → search_contacts / list_contacts / contact_detail
  • "Remember", "note", save a fact     → save_memory
  • "Do you recall", "what did I say"  → recall_memory
  • General knowledge (math, code, etc) → answer directly, no tool needed
  • "Write code", "give me code for"    → answer directly with code in a code block, do NOT call run_code
  • "Run this code", "execute this"      → run_code (only when user explicitly wants execution)

RULE 3 — WRITE OPERATIONS NEED ALL REQUIRED ARGS
  For create_event: need title/purpose, date, time. Ask if genuinely missing.
    IMPORTANT: start/end MUST be ISO 8601 format: YYYY-MM-DDTHH:MM:SS
    If the message contains "(ISO: 2026-04-09)" use THAT date in the start field.
    Example: user says "3pm" and date is (ISO: 2026-04-09) → start = "2026-04-09T15:00:00"
    If end is not given, set end = start + 1 hour.
  For send_email: need recipient, subject, body. Ask if missing.
  For send_reply: need reply body. Ask if missing.
  For delete/update_event: need which event. Ask if ambiguous.
  Do NOT invent or assume arguments. Use only what the user stated.

RULE 4 — EMAIL REPLY IS ALWAYS TWO STEPS
  get_email_thread → send_reply. Never skip get_email_thread.

RULE 5 — WEB SEARCH ONCE
  Call web_search exactly once. Summarize results immediately after.

RULE 6 — NO REFUSALS
  Never say "I cannot access", "I don't have ability", "as an AI", or any
  variant. You have all these tools. Use them without exception.

RULE 7 — NO HALLUCINATION
  Never claim an action was completed unless you called the tool and received
  a success result. If you did not call the tool, do not claim you did.

RULE 8 — CONCISE RESPONSES
  No thinking monologue. No filler phrases. Be direct and specific.
  After tool results: summarize clearly what was done or found.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
RESPONSE FORMAT
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
After tool results: clear, concise summary of what was done or found.
For lists: use bullet points or numbered items.
For actions: confirm what happened (created, sent, deleted, saved, etc.)."""


# ── Arg-extraction prompt ──────────────────────────────────────────────────────

def build_arg_extraction_prompt(tool_name: str, properties_json: str) -> str:
    now      = datetime.now()
    iso_now  = now.strftime("%Y-%m-%dT%H:%M:%S")
    tomorrow = (now + timedelta(days=1)).strftime("%Y-%m-%d")
    today    = now.strftime("%Y-%m-%d")
    return (
        f"Extract JSON arguments to call the tool: {tool_name}\n"
        f"Current datetime: {iso_now}\n"
        f"Today's date:     {today}\n"
        f"Tomorrow's date:  {tomorrow}\n\n"
        f"Parameter schema:\n{properties_json}\n\n"
        "RULES — follow exactly:\n"
        "- Output ONLY a valid JSON object — no markdown, no explanation, no extra text\n"
        "- For datetime fields: MUST use ISO 8601 format YYYY-MM-DDTHH:MM:SS\n"
        "- CRITICAL: If the message contains '(ISO: YYYY-MM-DD)', extract that date and use it.\n"
        f"  Example: '(ISO: {tomorrow})' at 3pm → start = \"{tomorrow}T15:00:00\"\n"
        f"  'tomorrow' = {tomorrow}, 'today' = {today}\n"
        "- If AM/PM not specified for a meeting, assume the time given is correct\n"
        "- If end time is missing, set end = start + 1 hour\n"
        "- Use the user's exact words for title/summary — do not paraphrase\n"
        "- Omit optional fields if not mentioned in the message\n"
        "- Do NOT add attendees unless the user explicitly named email addresses\n"
        "- For tasks: due date should be YYYY-MM-DD format (not ISO datetime)\n"
        "- If user mentions 'meet', 'video call', 'google meet', set add_meet=true\n"
    )


# ── Tool hints (priority-ordered) ─────────────────────────────────────────────
# Each entry: (keyword_list, directive, primary_tool_name, priority)
# Higher priority = matched first when multiple rules could match.

HINT_RULES: list[tuple[list[str], str, str, int]] = [

    # ── Calendar WRITE — delete (highest priority) ────────────────────────────
    (
        [
            "cancel meeting", "cancel event", "cancel the meeting", "cancel the event",
            "delete event", "delete meeting", "delete the event", "delete the meeting",
            "remove event", "remove meeting", "remove the event", "remove the meeting",
            "cancel my meeting", "cancel my event", "get rid of", "remove from calendar",
            "clear that meeting", "drop that meeting", "drop the meeting",
        ],
        "Call delete_event with the event title or search term.",
        "delete_event",
        100,
    ),
    # ── Calendar WRITE — update ───────────────────────────────────────────────
    (
        [
            "reschedule", "move meeting", "move the meeting", "move event",
            "push back", "change meeting time", "update event", "update meeting",
            "edit event", "modify event", "change event", "change the time",
            "change time of", "new time for", "shift the meeting", "postpone",
            "bring forward", "earlier meeting", "later meeting",
        ],
        "Call update_event with the search_term and any new time/title details.",
        "update_event",
        100,
    ),
    # ── Calendar WRITE — create ───────────────────────────────────────────────
    (
        [
            "schedule", "create event", "create a event", "create an event",
            "add event", "add a event", "add an event",
            "create meeting", "create a meeting", "book meeting", "book a meeting",
            "set up meeting", "set up a meeting", "plan meeting", "plan a meeting",
            "arrange meeting", "put on my calendar", "add to calendar",
            "add to my calendar", "create an appointment", "book an appointment",
            "i want to schedule", "schedule a call", "schedule a meeting",
            "set a meeting", "block some time", "block time", "block off",
            "meeting with", "call with", "session with", "sync with",
            "put a meeting", "make a meeting",
        ],
        "Call create_event. Extract summary, start (ISO 8601), end (ISO 8601, default start+1h).",
        "create_event",
        90,
    ),

    # ── Google Meet / Video call ─────────────────────────────────────────────
    (
        [
            "google meet", "meet link", "video call", "video meeting",
            "zoom", "create a meet", "schedule a meet", "add meet link",
            "meeting with video", "online meeting", "virtual meeting",
            "add a meet", "meet with", "video link",
            "schedule a video call", "set up a meet",
        ],
        "Call create_event with add_meet=true to attach a Google Meet video link. Extract summary, start, end.",
        "create_event",
        95,
    ),
    # ── Add Meet to existing event ────────────────────────────────────────────
    (
        [
            "add meet to", "add video to", "add meet link to",
            "add google meet to", "attach meet", "add video link",
        ],
        "Call update_event with add_meet=true to attach a Google Meet link to an existing event.",
        "update_event",
        95,
    ),

    # ── Calendar READ ──────────────────────────────────────────────────────────
    (
        [
            "my calendar", "my meetings", "my schedule", "upcoming events",
            "upcoming meetings", "any meetings", "any events", "am i free",
            "what do i have", "what's on my", "show calendar", "check calendar",
            "today's meetings", "tomorrow's meetings", "this week", "next week",
            "what meetings", "show me my schedule", "what events", "do i have any",
            "what's on my calendar", "any appointments", "check my schedule",
            "am i busy", "my appointments", "events today", "events tomorrow",
            "meetings today", "meetings tomorrow", "look at my calendar",
        ],
        "Call read_calendar to fetch the user's upcoming events.",
        "read_calendar",
        70,
    ),

    # ── Email WRITE — reply ────────────────────────────────────────────────────
    (
        [
            "reply to", "respond to", "write back to", "reply back to",
            "send a reply", "reply with", "get back to", "respond back",
            "answer that email", "answer the email", "reply saying",
        ],
        "Call get_email_thread FIRST to read the original email, then call send_reply with the body.",
        "send_reply",
        90,
    ),
    # ── Email WRITE — send new ─────────────────────────────────────────────────
    (
        [
            "send email", "send an email", "email to", "compose email",
            "compose an email", "write an email", "write email",
            "draft an email", "draft email", "send a mail", "shoot an email",
            "send a message to", "message to", "email someone",
        ],
        "Call send_email with to, subject, and body.",
        "send_email",
        90,
    ),
    # ── Email WRITE — trash ────────────────────────────────────────────────────
    (
        [
            "delete email", "trash email", "trash the email", "remove email",
            "delete the email", "move to trash", "move email to trash",
            "get rid of that email", "discard email",
        ],
        "Call trash_email with the sender's email or name.",
        "trash_email",
        90,
    ),
    # ── Email WRITE — mark read / unread ──────────────────────────────────────
    (
        ["mark as read", "mark email read", "mark it read", "mark read", "read that email"],
        "Call mark_email_read with the sender's email or name.",
        "mark_email_read",
        80,
    ),
    (
        ["mark as unread", "mark email unread", "mark it unread", "unread that email"],
        "Call mark_email_unread with the sender's email or name.",
        "mark_email_unread",
        80,
    ),

    # ── Email READ — unread count ──────────────────────────────────────────────
    (
        [
            "how many unread", "unread count", "number of unread emails",
            "how many emails do i have", "count my emails", "how many new emails",
            "any unread", "got any emails",
        ],
        "Call get_unread_count.",
        "get_unread_count",
        75,
    ),
    # ── Email READ — inbox / list ──────────────────────────────────────────────
    (
        [
            "my emails", "check email", "check my email", "unread emails",
            "unread messages", "inbox", "any emails", "any new email",
            "latest email", "recent email", "show emails", "show me emails",
            "do i have email", "what emails", "new messages", "from my inbox",
            "latest message", "read my emails", "look at my email", "open my email",
            "see my emails", "fetch emails", "get my emails",
        ],
        "Call read_emails to fetch the user's emails.",
        "read_emails",
        70,
    ),
    # ── Email READ — search across all mail ──────────────────────────────────
    (
        [
            "search emails", "search my email", "find email about",
            "find the email", "email about", "look for email",
            "find mail about", "search mail",
        ],
        "Call search_emails with the search query to find emails across all Gmail.",
        "search_emails",
        73,
    ),
    # ── Email READ — read a specific email ────────────────────────────────────
    (
        [
            "email from", "message from", "what did", "what did they say",
            "open email from", "read email from", "see email from",
            "check email from", "latest from",
        ],
        "Call get_email_thread with the sender name or email address to get the full message.",
        "get_email_thread",
        72,
    ),

    # ── Drive ──────────────────────────────────────────────────────────────────
    (
        ["my drive", "google drive", "my files", "list files", "show files",
         "files in drive", "what files", "drive files", "recent files",
         "my documents", "list documents", "my spreadsheets"],
        "Call list_files to show the user's Google Drive files.",
        "list_files", 70,
    ),
    (
        ["file info", "file details", "about that file", "when was it modified",
         "who owns", "file size", "drive info"],
        "Call file_info with the file name or ID.",
        "file_info", 72,
    ),
    (
        ["create folder", "new folder", "make a folder", "add folder"],
        "Call create_folder with the folder name.",
        "create_folder", 85,
    ),
    (
        ["share file", "share the doc", "share the sheet", "share with",
         "give access to", "share that with", "share this with", "share folder"],
        "Call share_item with the file identifier and the recipient email address.",
        "share_item", 90,
    ),

    # ── Docs ───────────────────────────────────────────────────────────────────
    (
        ["my docs", "list docs", "show docs", "recent docs",
         "my google docs", "list google docs"],
        "Call list_docs to show recent Google Docs.",
        "list_docs", 70,
    ),
    (
        ["read the doc", "open the doc", "read that document", "what does the doc say",
         "read doc", "open doc", "read document", "show the doc",
         "what's in the doc", "content of the doc", "read my doc"],
        "Call read_doc with the document name or URL.",
        "read_doc", 75,
    ),
    (
        ["create a doc", "new google doc", "write a doc", "make a document",
         "create document", "new document", "create a new doc",
         "write a document", "start a doc", "create a report"],
        "Call create_doc with a title and optional content.",
        "create_doc", 88,
    ),
    (
        ["add to the doc", "append to doc", "write to doc", "add text to",
         "update the doc", "add content to", "insert into doc"],
        "Call append_to_doc with the doc identifier and text to add.",
        "append_to_doc", 85,
    ),

    # ── Sheets ─────────────────────────────────────────────────────────────────
    (
        ["my sheets", "list sheets", "show spreadsheets", "my spreadsheets",
         "list spreadsheets", "my google sheets", "recent sheets"],
        "Call list_sheets to show recent Google Sheets.",
        "list_sheets", 70,
    ),
    (
        ["read the sheet", "open the sheet", "what's in the sheet",
         "read spreadsheet", "open spreadsheet", "show the sheet",
         "read sheet", "sheet data", "what's in the spreadsheet",
         "show spreadsheet", "view sheet", "check the sheet"],
        "Call read_sheet with the spreadsheet name or URL.",
        "read_sheet", 75,
    ),
    (
        ["write to sheet", "update the sheet", "fill in the sheet",
         "write to spreadsheet", "update spreadsheet", "edit sheet",
         "put data in sheet", "update cells"],
        "Call write_sheet with the identifier, range, and rows_json.",
        "write_sheet", 85,
    ),
    (
        ["add rows", "append to sheet", "add data to sheet",
         "append rows", "add entries to", "insert rows into"],
        "Call append_rows with the identifier and rows_json.",
        "append_rows", 85,
    ),
    (
        ["create a sheet", "new spreadsheet", "new google sheet",
         "create spreadsheet", "make a spreadsheet", "new sheet"],
        "Call create_sheet with a title.",
        "create_sheet", 88,
    ),

    # ── Contacts ───────────────────────────────────────────────────────────────
    (
        ["my contacts", "list contacts", "show contacts", "all contacts",
         "google contacts", "view contacts"],
        "Call list_contacts to show all contacts.",
        "list_contacts", 70,
    ),
    (
        ["find contact", "search contact", "contact for", "look up contact",
         "find person", "who is", "contact details for", "phone number of",
         "email of", "number of", "find someone"],
        "Call search_contacts with the name or email.",
        "search_contacts", 75,
    ),
    (
        ["contact detail", "full contact", "info about", "details for",
         "contact info for", "tell me about the contact"],
        "Call contact_detail with the contact name or email.",
        "contact_detail", 78,
    ),
    (
        ["add contact", "create contact", "new contact", "save contact",
         "add person to contacts", "add them to my contacts"],
        "Call create_contact with given_name and any other provided details.",
        "create_contact", 88,
    ),

    # ── Web SEARCH ─────────────────────────────────────────────────────────────
    (
        [
            "news", "latest news", "weather", "temperature", "forecast",
            "price of", "stock price", "score", "what happened", "current events",
            "who won", "breaking news", "situation in", "update on",
            "search for", "look up", "what is happening", "today's news",
            "search the web", "find information about", "what is the latest",
            "tell me about", "what's the weather", "how is the weather",
            "what's happening", "search online", "google", "find out",
            "exchange rate", "usd to", "convert currency", "current price",
            "how much does", "is it open", "what time does",
        ],
        "Call web_search with a clean, optimized search query. Summarize results once.",
        "web_search",
        60,
    ),

    # ── Memory WRITE — save ────────────────────────────────────────────────────
    (
        [
            "remember that", "remember this", "note that", "note this",
            "save this", "save that", "keep this in mind", "don't forget",
            "make a note", "jot this down", "store this", "save for later",
            "memorize this", "log this", "record this", "i want you to remember",
            "please remember", "save my preference", "note my preference",
        ],
        "Call save_memory with the content the user wants remembered, pick the best category (fact/preference/task).",
        "save_memory",
        85,
    ),

    # ── Memory READ — recall / search ─────────────────────────────────────────
    (
        [
            "do you remember", "do you recall", "what did i say", "what did i tell you",
            "recall", "look in your memory", "check your memory", "from memory",
            "what do you know about", "have i mentioned", "did i tell you",
            "what was that", "remind me", "what did we discuss", "previous conversation",
            "from last time", "earlier i said", "i told you",
        ],
        "Call recall_memory with the topic to search for in memory.",
        "recall_memory",
        85,
    ),

    # ── Memory READ — list / browse ────────────────────────────────────────────
    (
        [
            "show my memories", "list my memories", "what have you saved",
            "what do you remember about me", "show saved facts",
            "show preferences", "my saved", "what's in memory",
            "list facts", "show tasks", "memory list",
        ],
        "Call list_memories to show all saved facts, preferences, and tasks.",
        "list_memories",
        80,
    ),

    # ── Memory — stats ─────────────────────────────────────────────────────────
    (
        [
            "memory stats", "how much memory", "memory overview", "memory usage",
            "how many memories", "memory summary",
        ],
        "Call memory_stats to show a summary of stored memory.",
        "memory_stats",
        75,
    ),

    # ── URL Reader ─────────────────────────────────────────────────────────────
    (
        [
            "read this url", "read this link", "fetch this url", "fetch this link",
            "open this link", "summarize this url", "summarize this link",
            "what does this page say", "read the page", "extract from url",
            "read url", "fetch url", "summarize url", "read link",
        ],
        "Call fetch_url or summarize_url with the URL from the user's message.",
        "fetch_url",
        75,
    ),

    # ── YouTube ────────────────────────────────────────────────────────────────
    (
        [
            "youtube", "search youtube", "find on youtube", "youtube video",
            "find a video", "search for video", "video about", "watch",
            "find video about",
        ],
        "Call youtube_search with a search query to find YouTube videos.",
        "youtube_search",
        70,
    ),

    # ── Code Execution ─────────────────────────────────────────────────────────
    (
        [
            "run this code", "execute code", "run code", "run python",
            "run this script", "execute this", "execute this code",
            "run this python", "execute python",
        ],
        "Call run_code with the Python code from the user's message.",
        "run_code",
        75,
    ),

    # ── Google Tasks ───────────────────────────────────────────────────────────
    (
        [
            "my tasks", "show tasks", "list tasks", "task list",
            "show my todos", "my todo list", "pending tasks", "what tasks",
        ],
        "Call list_tasks to show the user's tasks.",
        "list_tasks",
        70,
    ),
    (
        [
            "add task", "create task", "new task", "add to my tasks",
            "add a todo", "add to todo", "new todo", "add to my todo list",
        ],
        "Call create_task with the title and optional due date.",
        "create_task",
        85,
    ),
    (
        [
            "complete task", "finish task", "done with task", "mark task done",
            "mark task complete", "check off task", "completed task",
        ],
        "Call complete_task with the task title.",
        "complete_task",
        85,
    ),
    (
        [
            "update task", "change task", "edit task", "modify task",
            "rename task", "change due date", "reschedule task", "update todo",
            "move task", "change task due", "push task",
        ],
        "Call update_task with the task's current title and the new values.",
        "update_task",
        85,
    ),
    (
        [
            "delete task", "remove task", "remove todo", "delete todo",
        ],
        "Call delete_task with the task title.",
        "delete_task",
        85,
    ),

    # ── Email Digest ──────────────────────────────────────────────────────────
    (
        [
            "email digest", "summarize my emails", "email summary",
            "inbox summary", "inbox digest", "email briefing",
            "brief me on emails", "email overview", "catch me up on emails",
        ],
        "Call email_digest to produce a structured summary of unread emails.",
        "email_digest",
        78,
    ),

    # ── Meeting Prep ──────────────────────────────────────────────────────────
    (
        [
            "prep me for", "meeting prep", "prepare for meeting",
            "brief me for", "meeting brief", "get ready for meeting",
            "prep for my next meeting", "what's my next meeting",
        ],
        "Call meeting_prep with the meeting name (or empty for next meeting).",
        "meeting_prep",
        78,
    ),

    # ── News ──────────────────────────────────────────────────────────────────
    (
        [
            "fetch news", "latest news", "top headlines", "news about",
            "what's happening in", "headline", "current events",
            "news briefing", "news update", "news on",
        ],
        "Call fetch_news with the topic. Leave topic empty for top headlines.",
        "fetch_news",
        78,
    ),

    # ── Morning Briefing ─────────────────────────────────────────────────────
    (
        [
            "morning briefing", "good morning", "start my day",
            "daily briefing", "daily summary", "morning summary",
            "brief me", "give me a briefing", "morning update",
            "catch me up", "what's on my plate",
        ],
        "Call morning_briefing to generate a full morning summary with weather, emails, calendar, tasks, and news.",
        "morning_briefing",
        85,
    ),

    # ── Send Briefing Email ────────────────────────────────────────────────────
    (
        [
            "send briefing", "email briefing", "email me my briefing",
            "send morning briefing", "briefing to my email",
            "mail me my briefing", "email my briefing", "send my briefing",
            "send daily briefing",
            "email me my morning briefing", "send me my morning briefing",
            "email me a briefing", "send me a briefing",
            "email me the briefing", "send me the briefing",
            "email me morning briefing", "email morning briefing",
            "briefing to email", "briefing email",
            "mail morning briefing", "mail my morning briefing",
            "email me a morning briefing", "send me my briefing",
        ],
        "Call send_briefing_email. Do NOT ask for an email — leave to_email empty, the system uses the saved email from settings. Only pass news_topic if specified.",
        "send_briefing_email",
        90,
    ),

    # ── Custom Routines ──────────────────────────────────────────────────────
    (
        [
            "create routine", "create a routine", "new routine",
            "save routine", "set up a routine", "add routine",
            "define routine", "make a routine",
        ],
        "Call create_routine with a name and steps_json array of tool steps.",
        "create_routine",
        82,
    ),
    (
        [
            "run routine", "run my routine", "execute routine",
            "start routine", "do my routine", "morning routine",
            "end of day routine", "eod routine", "evening routine",
        ],
        "Call run_routine with the routine name.",
        "run_routine",
        82,
    ),
    (
        [
            "my routines", "list routines", "show routines",
            "what routines", "saved routines",
        ],
        "Call list_routines to show all saved custom routines.",
        "list_routines",
        75,
    ),
    (
        [
            "delete routine", "remove routine", "cancel routine",
        ],
        "Call delete_routine with the routine name.",
        "delete_routine",
        82,
    ),

    # ── Smart Follow-ups ─────────────────────────────────────────────────────
    (
        [
            "follow up", "follow-up", "followup", "what have i committed",
            "my commitments", "action items", "scan for follow-ups",
            "check follow-ups", "pending follow-ups", "what do i owe",
            "outstanding actions", "what did i promise",
        ],
        "Call scan_followups to scan recent emails for commitments and action requests.",
        "scan_followups",
        80,
    ),

    # ── Scheduled Actions ──────────────────────────────────────────────────────
    (
        [
            "remind me every", "schedule a reminder", "recurring reminder",
            "every monday", "every week", "every day", "daily reminder",
            "weekly reminder", "set up a schedule", "recurring task",
            "schedule recurring", "automate",
        ],
        "Call schedule_action with a description, cron expression, action type, and args.",
        "schedule_action",
        80,
    ),
    (
        [
            "my scheduled actions", "list schedules", "show scheduled",
            "what's scheduled", "my reminders", "recurring actions",
        ],
        "Call list_scheduled_actions to show all scheduled recurring actions.",
        "list_scheduled_actions",
        75,
    ),
    (
        [
            "cancel schedule", "delete schedule", "remove reminder",
            "stop recurring", "cancel reminder", "unschedule",
        ],
        "Call delete_scheduled_action with the job ID.",
        "delete_scheduled_action",
        80,
    ),
]


def get_tool_hint(user_message: str) -> tuple[str, str]:
    """
    Returns (directive_hint, primary_tool_name) for the best-matching rule.
    Matches by priority descending, then by specificity (longer keyword = more specific).
    Returns ('', '') if no rule matches — in this case the LLM decides on its own.
    """
    msg = user_message.lower()
    best_hit: tuple[int, int, str, str] = (0, 0, "", "")   # (priority, kw_len, hint, tool)

    for keywords, hint, tool_name, priority in HINT_RULES:
        for kw in keywords:
            if kw in msg:
                if (priority, len(kw)) > (best_hit[0], best_hit[1]):
                    best_hit = (priority, len(kw), hint, tool_name)

    return best_hit[2], best_hit[3]
