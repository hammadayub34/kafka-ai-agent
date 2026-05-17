"""
Google Sheets Tool
━━━━━━━━━━━━━━━━━━
Features:
  · List recent spreadsheets from Drive
  · Read data from any range (A1 notation)
  · Write / overwrite a range with new values
  · Append rows to the end of a sheet
  · Create new blank spreadsheets
  · Resolve sheets by name, ID, or URL
"""
import json
import re
from app.core.google_services import get_service

_SHEET_MIME = "application/vnd.google-apps.spreadsheet"


def _sheets():
    return get_service("sheets", "v4")

def _drive():
    return get_service("drive", "v3")


def _resolve_sheet_id(identifier: str) -> tuple[str, str]:
    """Returns (spreadsheet_id, title). Accepts ID, URL, or name."""
    svc = _drive()

    # Extract ID from URL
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
    q = f"name contains '{identifier}' and mimeType='{_SHEET_MIME}' and trashed=false"
    results = svc.files().list(q=q, pageSize=5, fields="files(id,name)",
                                orderBy="modifiedTime desc").execute()
    files = results.get("files", [])
    if not files:
        raise ValueError(f"No spreadsheet found matching '{identifier}'")
    return files[0]["id"], files[0]["name"]


def _parse_rows(rows_input: str | list) -> list[list]:
    """Parse rows input: accepts JSON array-of-arrays or plain string rows."""
    if isinstance(rows_input, list):
        return rows_input
    s = rows_input.strip()
    if s.startswith("[[") or s.startswith("[\"") or s.startswith("[\n"):
        try:
            return json.loads(s)
        except Exception:
            pass
    # Fall back: split by newlines, then commas
    return [row.split(",") for row in s.strip().splitlines() if row.strip()]


def _fmt_table(values: list[list]) -> str:
    """Format rows as a markdown-style table."""
    if not values:
        return "(empty)"
    rows = [[str(c) for c in row] for row in values]
    # Column widths
    max_cols = max(len(r) for r in rows)
    col_w = [0] * max_cols
    for row in rows:
        for i, cell in enumerate(row):
            col_w[i] = max(col_w[i], min(len(cell), 30))

    def fmt_row(row: list[str]) -> str:
        cells = []
        for i in range(max_cols):
            cell = row[i] if i < len(row) else ""
            cells.append(cell[:30].ljust(col_w[i]))
        return "| " + " | ".join(cells) + " |"

    lines = [fmt_row(rows[0])]
    lines.append("|" + "|".join("-" * (w + 2) for w in col_w) + "|")
    for row in rows[1:]:
        lines.append(fmt_row(row))
    return "\n".join(lines)


# ── List ────────────────────────────────────────────────────────────────────────

def list_sheets(max_results: int = 10) -> str:
    """List recent Google Sheets from Drive."""
    try:
        svc = _drive()
        results = svc.files().list(
            q=f"mimeType='{_SHEET_MIME}' and trashed=false",
            pageSize=min(max_results, 20),
            fields="files(id,name,modifiedTime,owners,webViewLink)",
            orderBy="modifiedTime desc",
        ).execute()
        files = results.get("files", [])

        if not files:
            return "📊 No Google Sheets found in your Drive."

        from app.tools.drive_tool import _fmt_date
        lines = [f"📊 **Your Google Sheets** ({len(files)} recent)\n"]
        for i, f in enumerate(files, 1):
            age  = _fmt_date(f.get("modifiedTime"))
            link = f.get("webViewLink", "")
            lines.append(f"{i}. **{f['name']}** — {age}")
            if link: lines.append(f"   🔗 {link}")
            lines.append("")

        return "\n".join(lines).strip()

    except Exception as e:
        return f"Sheets list error: {e}"


# ── Read ────────────────────────────────────────────────────────────────────────

def read_sheet(identifier: str, range_str: str = "") -> str:
    """
    Read data from a Google Sheet.
    identifier — sheet name, ID, or URL.
    range_str  — A1 notation range (e.g. "Sheet1!A1:D20"). Defaults to first sheet.
    """
    try:
        sheet_id, sheet_name = _resolve_sheet_id(identifier)
        svc = _sheets()

        # Default range: entire first sheet
        if not range_str:
            meta   = svc.spreadsheets().get(spreadsheetId=sheet_id).execute()
            sheets = meta.get("sheets", [])
            if sheets:
                range_str = sheets[0]["properties"]["title"]

        result = svc.spreadsheets().values().get(
            spreadsheetId=sheet_id,
            range=range_str,
            valueRenderOption="FORMATTED_VALUE",
        ).execute()
        values = result.get("values", [])

        if not values:
            return f"📊 **{sheet_name}** — range `{range_str}` is empty."

        row_count = len(values)
        col_count = max(len(r) for r in values)
        table_str = _fmt_table(values[:50])  # cap at 50 rows in display

        lines = [
            f"📊 **{sheet_name}**",
            f"   📐 Range: `{range_str}` — {row_count} rows × {col_count} cols",
        ]
        if row_count > 50:
            lines.append(f"   ⚠ Showing first 50 of {row_count} rows.")
        lines.append("")
        lines.append(table_str)

        return "\n".join(lines)

    except Exception as e:
        return f"Sheets read error: {e}"


# ── Write ───────────────────────────────────────────────────────────────────────

def write_to_sheet(identifier: str, range_str: str, rows_json: str) -> str:
    """
    Write data to a specific range in a Google Sheet.
    rows_json — JSON array-of-arrays: [["Name","Email"],["Alice","a@example.com"]]
    """
    try:
        sheet_id, sheet_name = _resolve_sheet_id(identifier)
        svc  = _sheets()
        rows = _parse_rows(rows_json)

        svc.spreadsheets().values().update(
            spreadsheetId=sheet_id,
            range=range_str,
            valueInputOption="USER_ENTERED",
            body={"values": rows},
        ).execute()

        link = f"https://docs.google.com/spreadsheets/d/{sheet_id}/edit"
        return (
            f"✅ **Sheet Updated: {sheet_name}**\n"
            f"   📐 Range:  `{range_str}`\n"
            f"   📊 Rows:   {len(rows)} row(s), {max(len(r) for r in rows)} col(s)\n"
            f"   🔗 {link}"
        )
    except Exception as e:
        return f"Sheets write error: {e}"


def append_sheet_rows(identifier: str, rows_json: str) -> str:
    """
    Append rows to the end of a Google Sheet.
    rows_json — JSON array-of-arrays.
    """
    try:
        sheet_id, sheet_name = _resolve_sheet_id(identifier)
        svc  = _sheets()
        rows = _parse_rows(rows_json)

        # Determine sheet name for range
        meta       = svc.spreadsheets().get(spreadsheetId=sheet_id).execute()
        first_tab  = meta["sheets"][0]["properties"]["title"]

        result = svc.spreadsheets().values().append(
            spreadsheetId=sheet_id,
            range=first_tab,
            valueInputOption="USER_ENTERED",
            insertDataOption="INSERT_ROWS",
            body={"values": rows},
        ).execute()

        updated = result.get("updates", {}).get("updatedRange", "")
        link    = f"https://docs.google.com/spreadsheets/d/{sheet_id}/edit"
        return (
            f"✅ **Rows Appended: {sheet_name}**\n"
            f"   📊 Added {len(rows)} row(s) → {updated}\n"
            f"   🔗 {link}"
        )
    except Exception as e:
        return f"Sheets append error: {e}"


# ── Create ──────────────────────────────────────────────────────────────────────

def create_sheet(title: str) -> str:
    """Create a new blank Google Spreadsheet."""
    try:
        svc    = _sheets()
        result = svc.spreadsheets().create(
            body={"properties": {"title": title}},
            fields="spreadsheetId,spreadsheetUrl",
        ).execute()
        sid  = result["spreadsheetId"]
        link = result["spreadsheetUrl"]
        return (
            f"✅ **Spreadsheet Created: {title}**\n"
            f"   🔗 {link}"
        )
    except Exception as e:
        return f"Sheets create error: {e}"
