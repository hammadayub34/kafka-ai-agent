"""
Google People / Contacts Tool
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Features:
  · List all contacts with names, emails, phones, organizations
  · Search contacts by name or email
  · Get detailed info for a specific contact
  · Create new contacts
  · Relative age / last-updated timestamps
"""
from app.core.google_services import get_service

_READ_MASK = "names,emailAddresses,phoneNumbers,organizations,biographies,addresses,birthdays"


def _people():
    return get_service("people", "v1")


def _fmt_contact(person: dict, index: int | None = None) -> str:
    """Format a single contact as a rich multi-line string."""
    names  = person.get("names", [{}])
    emails = person.get("emailAddresses", [])
    phones = person.get("phoneNumbers", [])
    orgs   = person.get("organizations", [])
    bios   = person.get("biographies", [])
    addrs  = person.get("addresses", [])
    bdays  = person.get("birthdays", [])

    display_name = names[0].get("displayName", "(no name)") if names else "(no name)"
    prefix = f"{index}. " if index is not None else "• "
    lines  = [f"{prefix}**{display_name}**"]

    for e in emails[:3]:
        label = e.get("type", "email").capitalize()
        lines.append(f"   ✉  {e['value']}  ({label})")
    for p in phones[:3]:
        label = p.get("type", "phone").capitalize()
        lines.append(f"   📞 {p['value']}  ({label})")
    for o in orgs[:1]:
        org_name = o.get("name", "")
        title    = o.get("title", "")
        if org_name: lines.append(f"   🏢 {org_name}" + (f" — {title}" if title else ""))
    for a in addrs[:1]:
        addr = a.get("formattedValue", "")
        if addr: lines.append(f"   📍 {addr}")
    for b in bdays[:1]:
        bd = b.get("date", {})
        if bd.get("day"):
            lines.append(f"   🎂 {bd.get('day')}/{bd.get('month')}/{bd.get('year','')}")
    for bio in bios[:1]:
        txt = bio.get("value", "")[:120]
        if txt: lines.append(f"   📝 {txt}")

    return "\n".join(lines)


# ── List ────────────────────────────────────────────────────────────────────────

def list_contacts(max_results: int = 20) -> str:
    """List all contacts from Google Contacts."""
    try:
        svc = _people()
        results = svc.people().connections().list(
            resourceName="people/me",
            pageSize=min(max_results, 100),
            personFields=_READ_MASK,
            sortOrder="LAST_MODIFIED_DESCENDING",
        ).execute()

        connections = results.get("connections", [])
        if not connections:
            return "👥 No contacts found in your Google Contacts."

        total = results.get("totalItems", len(connections))
        lines = [f"👥 **Contacts** ({len(connections)} of {total})\n"]

        for i, person in enumerate(connections, 1):
            lines.append(_fmt_contact(person, index=i))
            lines.append("")

        return "\n".join(lines).strip()

    except Exception as e:
        return f"Contacts error: {e}"


# ── Search ──────────────────────────────────────────────────────────────────────

def search_contacts(query: str, max_results: int = 5) -> str:
    """Search contacts by name, email, or phone."""
    try:
        svc = _people()
        results = svc.people().searchContacts(
            query=query,
            readMask=_READ_MASK,
            sources=["READ_SOURCE_TYPE_CONTACT"],
            pageSize=min(max_results, 10),
        ).execute()

        people = results.get("results", [])
        if not people:
            return f"🔍 No contacts found matching **'{query}'**."

        lines = [f"🔍 **Contact Search: '{query}'** ({len(people)} result(s))\n"]
        for i, r in enumerate(people, 1):
            person = r.get("person", {})
            lines.append(_fmt_contact(person, index=i))
            lines.append("")

        return "\n".join(lines).strip()

    except Exception as e:
        return f"Contacts search error: {e}"


# ── Get Detail ──────────────────────────────────────────────────────────────────

def get_contact_detail(name_or_email: str) -> str:
    """
    Get full details for a specific contact.
    Searches by name or email, returns the best match.
    """
    try:
        svc = _people()
        results = svc.people().searchContacts(
            query=name_or_email,
            readMask=_READ_MASK,
            sources=["READ_SOURCE_TYPE_CONTACT"],
            pageSize=3,
        ).execute()

        people = results.get("results", [])
        if not people:
            return f"❌ No contact found matching **'{name_or_email}'**."

        person = people[0].get("person", {})
        names  = person.get("names", [{}])
        display_name = names[0].get("displayName", name_or_email) if names else name_or_email

        lines = [
            f"👤 **{display_name}** — Full Contact Details\n",
            _fmt_contact(person),
        ]

        # Resource name for reference
        rn = person.get("resourceName", "")
        if rn:
            lines.append(f"\n   🆔 Resource: {rn}")

        return "\n".join(lines)

    except Exception as e:
        return f"Contact detail error: {e}"


# ── Create ──────────────────────────────────────────────────────────────────────

def create_contact(
    given_name: str,
    family_name: str = "",
    email: str = "",
    phone: str = "",
    organization: str = "",
    job_title: str = "",
) -> str:
    """Create a new contact in Google Contacts."""
    try:
        svc  = _people()
        body: dict = {
            "names": [{"givenName": given_name, "familyName": family_name}],
        }
        if email:
            body["emailAddresses"] = [{"value": email, "type": "work"}]
        if phone:
            body["phoneNumbers"] = [{"value": phone, "type": "mobile"}]
        if organization:
            body["organizations"] = [{"name": organization, "title": job_title}]

        person = svc.people().createContact(body=body).execute()
        display_name = (
            person.get("names", [{}])[0].get("displayName", f"{given_name} {family_name}".strip())
        )

        lines = [f"✅ **Contact Created: {display_name}**"]
        if email:        lines.append(f"   ✉  {email}")
        if phone:        lines.append(f"   📞 {phone}")
        if organization: lines.append(f"   🏢 {organization}" + (f" — {job_title}" if job_title else ""))

        return "\n".join(lines)

    except Exception as e:
        return f"Contact create error: {e}"
