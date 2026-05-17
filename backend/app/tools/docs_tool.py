"""
Google Docs Tool
━━━━━━━━━━━━━━━━
Features:
  · List recent Google Docs with links
  · Read full document content (plain text extraction)
  · Create new documents with initial content
  · Append text to existing documents
  · Resolve docs by name, ID, or URL
"""
import re
from app.core.google_services import get_service

_DOC_MIME = "application/vnd.google-apps.document"


def _docs():
    return get_service("docs", "v1")

def _drive():
    return get_service("drive", "v3")


def _resolve_doc_id(identifier: str) -> tuple[str, str]:
    """Returns (doc_id, doc_name). Accepts ID, URL, or name."""
    svc = _drive()

    # Extract ID from Google Docs URL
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
    q = f"name contains '{identifier}' and mimeType='{_DOC_MIME}' and trashed=false"
    results = svc.files().list(q=q, pageSize=5, fields="files(id,name)",
                                orderBy="modifiedTime desc").execute()
    files = results.get("files", [])
    if not files:
        raise ValueError(f"No Google Doc found matching '{identifier}'")
    return files[0]["id"], files[0]["name"]


def _extract_text(doc: dict) -> str:
    """Recursively extract plain text from a Docs API document object."""
    parts: list[str] = []

    def _process_elements(elements: list) -> None:
        for elem in elements:
            if "paragraph" in elem:
                for pe in elem["paragraph"].get("elements", []):
                    if "textRun" in pe:
                        parts.append(pe["textRun"].get("content", ""))
            elif "table" in elem:
                for row in elem["table"].get("tableRows", []):
                    row_cells = []
                    for cell in row.get("tableCells", []):
                        cell_parts: list[str] = []
                        for cell_elem in cell.get("content", []):
                            if "paragraph" in cell_elem:
                                for pe in cell_elem["paragraph"].get("elements", []):
                                    if "textRun" in pe:
                                        cell_parts.append(pe["textRun"].get("content", ""))
                        row_cells.append("".join(cell_parts).strip())
                    parts.append(" | ".join(row_cells) + "\n")
            elif "sectionBreak" in elem:
                parts.append("\n---\n")

    _process_elements(doc.get("body", {}).get("content", []))
    return "".join(parts).strip()


# ── List ────────────────────────────────────────────────────────────────────────

def list_docs(max_results: int = 10) -> str:
    """List recent Google Docs from Drive."""
    try:
        svc = _drive()
        results = svc.files().list(
            q=f"mimeType='{_DOC_MIME}' and trashed=false",
            pageSize=min(max_results, 20),
            fields="files(id,name,modifiedTime,owners,webViewLink)",
            orderBy="modifiedTime desc",
        ).execute()
        files = results.get("files", [])

        if not files:
            return "📄 No Google Docs found in your Drive."

        from app.tools.drive_tool import _fmt_date
        lines = [f"📄 **Your Google Docs** ({len(files)} recent)\n"]
        for i, f in enumerate(files, 1):
            age   = _fmt_date(f.get("modifiedTime"))
            owner = f.get("owners", [{}])[0].get("displayName", "")
            link  = f.get("webViewLink", "")
            lines.append(f"{i}. **{f['name']}** — {age}")
            if owner: lines.append(f"   👤 {owner}")
            if link:  lines.append(f"   🔗 {link}")
            lines.append("")

        return "\n".join(lines).strip()

    except Exception as e:
        return f"Docs list error: {e}"


# ── Read ────────────────────────────────────────────────────────────────────────

def read_doc(identifier: str, max_chars: int = 8000) -> str:
    """
    Read the full text content of a Google Doc.
    identifier — doc name, ID, or URL.
    """
    try:
        doc_id, doc_name = _resolve_doc_id(identifier)
        svc = _docs()
        doc = svc.documents().get(documentId=doc_id).execute()
        text = _extract_text(doc)

        truncated = len(text) > max_chars
        display   = text[:max_chars] if truncated else text

        lines = [
            f"📄 **{doc_name}**",
            f"   📏 {len(text):,} characters{' (truncated to first 8 000)' if truncated else ''}",
            "",
            display,
        ]
        if truncated:
            lines.append(f"\n…(document continues — {len(text) - max_chars:,} more chars)")

        return "\n".join(lines)

    except Exception as e:
        return f"Docs read error: {e}"


# ── Create ──────────────────────────────────────────────────────────────────────

def create_doc(title: str, content: str = "") -> str:
    """
    Create a new Google Doc with optional initial content.
    """
    try:
        svc = _docs()
        doc = svc.documents().create(body={"title": title}).execute()
        doc_id = doc["documentId"]
        link   = f"https://docs.google.com/document/d/{doc_id}/edit"

        if content:
            svc.documents().batchUpdate(
                documentId=doc_id,
                body={"requests": [{"insertText": {"location": {"index": 1}, "text": content}}]},
            ).execute()

        return (
            f"✅ **Doc Created: {title}**\n"
            f"   📝 Content: {'Added (' + str(len(content)) + ' chars)' if content else 'Empty'}\n"
            f"   🔗 {link}"
        )
    except Exception as e:
        return f"Docs create error: {e}"


# ── Append ──────────────────────────────────────────────────────────────────────

def append_to_doc(identifier: str, text: str) -> str:
    """
    Append text to the end of an existing Google Doc.
    identifier — doc name, ID, or URL.
    """
    try:
        doc_id, doc_name = _resolve_doc_id(identifier)
        svc = _docs()

        # Get current end index
        doc       = svc.documents().get(documentId=doc_id).execute()
        body      = doc.get("body", {})
        content   = body.get("content", [])
        end_index = content[-1].get("endIndex", 1) if content else 1

        svc.documents().batchUpdate(
            documentId=doc_id,
            body={"requests": [
                {"insertText": {"location": {"index": end_index - 1}, "text": "\n" + text}}
            ]},
        ).execute()

        link = f"https://docs.google.com/document/d/{doc_id}/edit"
        return (
            f"✅ **Appended to: {doc_name}**\n"
            f"   📝 Added {len(text)} characters.\n"
            f"   🔗 {link}"
        )
    except Exception as e:
        return f"Docs append error: {e}"
