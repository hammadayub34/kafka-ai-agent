"""
Google Drive Tool
━━━━━━━━━━━━━━━━
Features:
  · List / search files with rich metadata (size, owner, last modified)
  · Get detailed info for a specific file or folder
  · Create folders
  · Share files / folders with specific permissions
  · Resolve files by name, ID, or URL
"""
import re
from datetime import datetime, timezone
from app.core.google_services import get_service

_MIME_LABELS = {
    "application/vnd.google-apps.document":     "📄 Doc",
    "application/vnd.google-apps.spreadsheet":  "📊 Sheet",
    "application/vnd.google-apps.presentation": "📽 Slides",
    "application/vnd.google-apps.folder":       "📁 Folder",
    "application/vnd.google-apps.form":         "📋 Form",
    "application/pdf":                          "📕 PDF",
    "image/jpeg":                               "🖼 JPEG",
    "image/png":                                "🖼 PNG",
}


def _drive():
    return get_service("drive", "v3")


def _mime_label(mime: str) -> str:
    return _MIME_LABELS.get(mime, "📄 File")


def _fmt_size(size_str: str | None) -> str:
    if not size_str:
        return ""
    size = int(size_str)
    if size < 1024:         return f"{size} B"
    if size < 1024 ** 2:    return f"{size // 1024} KB"
    if size < 1024 ** 3:    return f"{size // (1024 ** 2)} MB"
    return f"{size // (1024 ** 3)} GB"


def _fmt_date(iso: str | None) -> str:
    if not iso:
        return ""
    try:
        dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
        now = datetime.now(timezone.utc)
        delta = now - dt
        secs = int(delta.total_seconds())
        if secs < 3600:   return f"{secs // 60} min ago"
        if secs < 86400:  return f"{secs // 3600}h ago"
        if secs < 172800: return "Yesterday"
        if secs < 7 * 86400: return f"{secs // 86400} days ago"
        return dt.strftime("%d %b %Y")
    except Exception:
        return iso[:10]


def _resolve_file(svc, identifier: str, mime_type: str = "") -> tuple[str, str]:
    """Returns (file_id, file_name). Accepts ID, URL, or name."""
    # Extract ID from Google URL
    url_match = re.search(r'/d/([a-zA-Z0-9_-]{20,})', identifier)
    if url_match:
        fid = url_match.group(1)
        meta = svc.files().get(fileId=fid, fields="id,name").execute()
        return meta["id"], meta["name"]

    # Try as raw ID
    if re.match(r'^[a-zA-Z0-9_-]{20,}$', identifier.strip()):
        try:
            meta = svc.files().get(fileId=identifier.strip(), fields="id,name").execute()
            return meta["id"], meta["name"]
        except Exception:
            pass

    # Search by name
    q = f"name contains '{identifier}' and trashed=false"
    if mime_type:
        q += f" and mimeType='{mime_type}'"
    results = svc.files().list(q=q, pageSize=5,
                               fields="files(id,name,mimeType)",
                               orderBy="modifiedTime desc").execute()
    files = results.get("files", [])
    if not files:
        raise ValueError(f"No file found matching '{identifier}'")
    return files[0]["id"], files[0]["name"]


# ── List / Search ───────────────────────────────────────────────────────────────

def list_drive_files(query: str = "", mime_type: str = "", max_results: int = 10) -> str:
    """
    List or search files in Google Drive.
    query     — optional name search (e.g. "Q1 report")
    mime_type — optional filter: 'doc', 'sheet', 'folder', 'pdf'
    """
    try:
        svc = _drive()
        mime_map = {
            "doc":    "application/vnd.google-apps.document",
            "sheet":  "application/vnd.google-apps.spreadsheet",
            "slides": "application/vnd.google-apps.presentation",
            "folder": "application/vnd.google-apps.folder",
            "pdf":    "application/pdf",
        }
        resolved_mime = mime_map.get(mime_type.lower(), mime_type)

        q_parts = ["trashed=false"]
        if query:
            q_parts.append(f"name contains '{query}'")
        if resolved_mime:
            q_parts.append(f"mimeType='{resolved_mime}'")

        results = svc.files().list(
            q=" and ".join(q_parts),
            pageSize=min(max_results, 20),
            fields="files(id,name,mimeType,modifiedTime,size,owners,webViewLink,shared)",
            orderBy="modifiedTime desc",
        ).execute()

        files = results.get("files", [])
        if not files:
            msg = f"No files found"
            if query: msg += f" matching '{query}'"
            return f"📂 {msg}."

        label = f"'{query}'" if query else "recent"
        lines = [f"📂 **Drive Files** — {label} ({len(files)} result(s))\n"]

        for i, f in enumerate(files, 1):
            type_label = _mime_label(f.get("mimeType", ""))
            size_str   = _fmt_size(f.get("size"))
            age        = _fmt_date(f.get("modifiedTime"))
            owner      = f.get("owners", [{}])[0].get("displayName", "")
            shared     = "🔗 shared" if f.get("shared") else ""
            link       = f.get("webViewLink", "")

            meta_parts = [p for p in [age, size_str, owner, shared] if p]

            lines.append(f"{i}. {type_label} **{f['name']}**")
            lines.append(f"   📅 {' · '.join(meta_parts)}")
            if link: lines.append(f"   🔗 {link}")
            lines.append("")

        return "\n".join(lines).strip()

    except Exception as e:
        return f"Drive error: {e}"


def get_drive_file_info(identifier: str) -> str:
    """Get detailed metadata for a specific file or folder."""
    try:
        svc = _drive()
        fid, _ = _resolve_file(svc, identifier)
        f = svc.files().get(
            fileId=fid,
            fields="id,name,mimeType,modifiedTime,createdTime,size,owners,"
                   "webViewLink,shared,parents,description,permissions",
        ).execute()

        lines = [
            f"📄 **{f.get('name')}**",
            f"   🏷  Type:     {_mime_label(f.get('mimeType', ''))}",
            f"   📅 Modified: {_fmt_date(f.get('modifiedTime'))}",
            f"   🗓 Created:  {_fmt_date(f.get('createdTime'))}",
        ]
        if f.get("size"):
            lines.append(f"   💾 Size:     {_fmt_size(f.get('size'))}")
        if f.get("owners"):
            lines.append(f"   👤 Owner:    {f['owners'][0].get('displayName','')}")
        if f.get("shared"):
            perms = f.get("permissions", [])
            shared_with = [p.get("emailAddress", p.get("displayName", "")) for p in perms
                           if p.get("role") != "owner"]
            if shared_with:
                lines.append(f"   👥 Shared:  {', '.join(shared_with[:5])}")
        if f.get("description"):
            lines.append(f"   📝 Desc:    {f['description'][:120]}")
        if f.get("webViewLink"):
            lines.append(f"   🔗 {f['webViewLink']}")

        return "\n".join(lines)

    except Exception as e:
        return f"Drive error: {e}"


# ── Create ──────────────────────────────────────────────────────────────────────

def create_drive_folder(name: str, parent_id: str = "") -> str:
    """Create a folder in Google Drive. parent_id is optional."""
    try:
        svc  = _drive()
        body: dict = {
            "name":     name,
            "mimeType": "application/vnd.google-apps.folder",
        }
        if parent_id:
            body["parents"] = [parent_id]

        folder = svc.files().create(body=body, fields="id,name,webViewLink").execute()
        return (
            f"✅ **Folder Created: {folder['name']}**\n"
            f"   🔗 {folder.get('webViewLink', '')}"
        )
    except Exception as e:
        return f"Drive create error: {e}"


# ── Share ───────────────────────────────────────────────────────────────────────

def share_drive_item(identifier: str, email: str, role: str = "reader") -> str:
    """
    Share a file or folder with a user.
    role: 'reader' | 'commenter' | 'writer' | 'owner'
    """
    try:
        svc = _drive()
        fid, fname = _resolve_file(svc, identifier)

        valid_roles = {"reader", "commenter", "writer", "owner"}
        role = role.lower() if role.lower() in valid_roles else "reader"

        svc.permissions().create(
            fileId=fid,
            body={"type": "user", "role": role, "emailAddress": email},
            sendNotificationEmail=True,
        ).execute()

        role_icons = {"reader": "👁", "commenter": "💬", "writer": "✏", "owner": "👑"}
        return (
            f"✅ **Shared: {fname}**\n"
            f"   👤 With:  {email}\n"
            f"   {role_icons.get(role, '🔑')} Role:  {role.title()}\n"
            f"   📬 Notification email sent."
        )
    except Exception as e:
        return f"Drive share error: {e}"
