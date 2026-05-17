"""
Scheduled actions — per-user, MongoDB-backed recurring tasks using APScheduler.

Jobs are stored in the MongoDB `scheduled_jobs` collection, scoped per user.
The APScheduler BackgroundScheduler runs in-process and restores jobs on import.

Usage:
    from app.services.scheduler import schedule_action, list_scheduled_actions, delete_scheduled_action
"""
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
import uuid
from datetime import datetime

from app.core.logger import log
from app.core.database import get_sync_db
from app.core.user_context import get_current_user_sync, set_current_user, clear_current_user


# ── Valid action types ───────────────────────────────────────────────────────

VALID_ACTION_TYPES = {"email_digest", "calendar_check", "custom_message", "morning_briefing_email"}


# ── Helpers ──────────────────────────────────────────────────────────────────

def _get_user_id() -> str:
    """Get user_id from thread-local context."""
    user = get_current_user_sync()
    if user and "_id" in user:
        return str(user["_id"])
    return ""


def _col():
    """Get the scheduled_jobs collection (sync PyMongo)."""
    return get_sync_db().scheduled_jobs


# ── Internal action executor ─────────────────────────────────────────────────


def _execute_scheduled_action(action_type: str, action_args: dict, user_id: str = "") -> None:
    """
    Run a scheduled action in the background.

    Loads the user from MongoDB and sets thread-local context so Google
    API calls (get_service) work correctly for per-user credentials.
    """
    log._log(
        20,  # logging.INFO
        "scheduled_action_executed",
        {
            "action_type": action_type,
            "action_args": {k: str(v)[:100] for k, v in action_args.items()},
            "user_id": user_id,
        },
    )

    # Set up per-user context for Google API calls
    if user_id:
        try:
            from bson import ObjectId
            user_doc = get_sync_db().users.find_one({"_id": ObjectId(user_id)})
            if user_doc:
                set_current_user(user_doc)
        except Exception as exc:
            log._log(40, "scheduled_action_context_error", {
                "error": str(exc), "user_id": user_id,
            })

    try:
        if action_type == "morning_briefing_email":
            from app.tools.briefing_tool import send_briefing_email
            to_email = action_args.get("to_email", "")
            news_topic = action_args.get("news_topic", "")
            result = send_briefing_email(to_email, news_topic)
            log._log(20, "briefing_email_sent", {"to": to_email, "result": result[:200]})
    except Exception as exc:
        log._log(40, "scheduled_action_error", {"error": str(exc), "action_type": action_type})
    finally:
        clear_current_user()


# ── Scheduler singleton ─────────────────────────────────────────────────────

_scheduler = BackgroundScheduler(daemon=True)
_scheduler.start()


def _restore_jobs() -> None:
    """Re-register every persisted job with the running scheduler."""
    try:
        jobs = list(_col().find({}))
    except Exception:
        return  # DB not yet available

    for meta in jobs:
        job_id = str(meta["_id"]) if "_id" in meta else meta.get("job_id", "")
        if not job_id:
            continue
        try:
            _scheduler.add_job(
                _execute_scheduled_action,
                trigger=CronTrigger.from_crontab(meta["cron"]),
                id=job_id,
                args=[meta["action_type"], meta["action_args"], meta.get("user_id", "")],
                replace_existing=True,
            )
        except Exception as exc:
            log._log(40, "scheduled_job_restore_error", {
                "job_id": job_id,
                "error": str(exc),
            })


_restore_jobs()


# ── Public API ───────────────────────────────────────────────────────────────


def schedule_action(
    description: str,
    cron_expression: str,
    action_type: str,
    action_args: dict,
) -> str:
    """
    Schedule a recurring job for the current user.

    Parameters
    ----------
    description : str
        Human-readable label for the job.
    cron_expression : str
        Five-field cron string (minute hour day month weekday).
    action_type : str
        One of: ``email_digest``, ``calendar_check``, ``custom_message``, ``morning_briefing_email``.
    action_args : dict
        Arbitrary arguments forwarded to ``_execute_scheduled_action``.
    """
    user_id = _get_user_id()
    if not user_id:
        return "Scheduler error: not authenticated."

    if action_type not in VALID_ACTION_TYPES:
        return (
            f"Invalid action_type '{action_type}'. "
            f"Must be one of: {', '.join(sorted(VALID_ACTION_TYPES))}"
        )

    try:
        trigger = CronTrigger.from_crontab(cron_expression)
    except (ValueError, TypeError) as exc:
        return f"Invalid cron expression '{cron_expression}': {exc}"

    job_id = f"sched_{uuid.uuid4().hex[:8]}"

    # Persist to MongoDB
    _col().insert_one({
        "_id": job_id,
        "user_id": user_id,
        "description": description,
        "cron": cron_expression,
        "action_type": action_type,
        "action_args": action_args,
        "created_at": datetime.now().isoformat(timespec="seconds"),
    })

    # Register with APScheduler
    _scheduler.add_job(
        _execute_scheduled_action,
        trigger=trigger,
        id=job_id,
        args=[action_type, action_args, user_id],
        replace_existing=True,
    )

    next_run = _scheduler.get_job(job_id)
    next_run_str = (
        str(next_run.next_run_time.strftime("%Y-%m-%d %H:%M"))
        if next_run and next_run.next_run_time
        else "unknown"
    )

    log._log(20, "scheduled_action_created", {
        "job_id": job_id,
        "user_id": user_id,
        "description": description[:100],
        "cron": cron_expression,
        "action_type": action_type,
    })

    return (
        f"Scheduled '{description}' (ID: {job_id})\n"
        f"  Cron: {cron_expression}\n"
        f"  Type: {action_type}\n"
        f"  Next run: {next_run_str}"
    )


def list_scheduled_actions() -> str:
    """
    List all scheduled jobs for the current user.
    """
    user_id = _get_user_id()
    if not user_id:
        return "Scheduler error: not authenticated."

    jobs = list(_col().find({"user_id": user_id}))
    if not jobs:
        return "No scheduled actions."

    lines: list[str] = []
    for meta in jobs:
        job_id = str(meta["_id"])
        ap_job = _scheduler.get_job(job_id)
        next_run = (
            ap_job.next_run_time.strftime("%Y-%m-%d %H:%M")
            if ap_job and ap_job.next_run_time
            else "not scheduled"
        )
        lines.append(
            f"- **{meta['description']}**\n"
            f"  ID: {job_id} | Cron: `{meta['cron']}` | Type: {meta['action_type']}\n"
            f"  Next run: {next_run} | Created: {meta.get('created_at', 'unknown')}"
        )

    return f"**Scheduled Actions ({len(lines)})**\n\n" + "\n\n".join(lines)


def delete_scheduled_action(job_id: str) -> str:
    """
    Remove a scheduled job by ID (only if it belongs to the current user).
    """
    user_id = _get_user_id()
    if not user_id:
        return "Scheduler error: not authenticated."

    meta = _col().find_one({"_id": job_id, "user_id": user_id})
    if not meta:
        return f"No scheduled action found with ID '{job_id}'."

    description = meta["description"]

    # Remove from APScheduler
    try:
        _scheduler.remove_job(job_id)
    except Exception:
        pass

    # Remove from MongoDB
    _col().delete_one({"_id": job_id})

    log._log(20, "scheduled_action_deleted", {
        "job_id": job_id,
        "user_id": user_id,
        "description": description[:100],
    })

    return f"Deleted scheduled action '{description}' (ID: {job_id})."
