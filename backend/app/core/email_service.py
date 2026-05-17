"""
Transactional email via Resend API — verification codes and password resets.
"""
import secrets

import resend

from app.core.config import settings


def _generate_code(length: int = 6) -> str:
    """Cryptographically-secure N-digit code (secrets, not random)."""
    return "".join(str(secrets.randbelow(10)) for _ in range(length))


def send_verification_email(to_email: str, code: str | None = None) -> tuple[str, bool]:
    """
    Send a 6-digit verification code to the given email.
    Returns (code, success).
    """
    if not settings.resend_api_key:
        raise RuntimeError("RESEND_API_KEY not configured")

    code = code or _generate_code()
    resend.api_key = settings.resend_api_key

    html = f"""
    <div style="font-family: 'Segoe UI', system-ui, sans-serif; max-width: 480px; margin: 0 auto; padding: 32px; background: #1a1a1a; border-radius: 12px; color: #e0e0e0;">
        <h1 style="color: #e8943e; font-size: 24px; margin: 0 0 8px 0;">Kafka AI Agent</h1>
        <p style="color: #999; font-size: 14px; margin: 0 0 24px 0;">Email Verification</p>
        <p style="font-size: 16px; line-height: 1.5; margin: 0 0 24px 0;">
            Your verification code is:
        </p>
        <div style="background: #2a2a2a; border: 1px solid #e8943e; border-radius: 8px; padding: 20px; text-align: center; margin: 0 0 24px 0;">
            <span style="font-family: 'Courier New', monospace; font-size: 36px; letter-spacing: 8px; color: #e8943e; font-weight: bold;">
                {code}
            </span>
        </div>
        <p style="font-size: 14px; color: #999; line-height: 1.5; margin: 0;">
            This code expires in 10 minutes. If you didn't request this, you can safely ignore this email.
        </p>
    </div>
    """

    try:
        result = resend.Emails.send({
            "from": "Kafka Agent <onboarding@resend.dev>",
            "to": to_email,
            "subject": f"Your verification code: {code}",
            "html": html,
        })
        # Resend returns an object with an 'id' on success
        if result and getattr(result, "id", None):
            return code, True
        # Might return a dict
        if isinstance(result, dict) and result.get("id"):
            return code, True
        return code, True  # If no error was raised, assume success
    except Exception as e:
        print(f"[EMAIL ERROR] Failed to send to {to_email}: {e}")
        return code, False


def send_password_reset_email(to_email: str, code: str | None = None) -> tuple[str, bool]:
    """
    Send a 6-digit password reset code. Returns (code, success).

    Same Resend flow as verification — kept as a separate function so the
    subject line and copy reflect the security-sensitive context (and so a
    future change to one template doesn't accidentally touch the other).
    """
    if not settings.resend_api_key:
        raise RuntimeError("RESEND_API_KEY not configured")

    code = code or _generate_code()
    resend.api_key = settings.resend_api_key

    html = f"""
    <div style="font-family: 'Segoe UI', system-ui, sans-serif; max-width: 480px; margin: 0 auto; padding: 32px; background: #1a1a1a; border-radius: 12px; color: #e0e0e0;">
        <h1 style="color: #e8943e; font-size: 24px; margin: 0 0 8px 0;">Kafka AI Agent</h1>
        <p style="color: #999; font-size: 14px; margin: 0 0 24px 0;">Password Reset</p>
        <p style="font-size: 16px; line-height: 1.5; margin: 0 0 24px 0;">
            We received a request to reset your password. Use this code to set a new one:
        </p>
        <div style="background: #2a2a2a; border: 1px solid #e8943e; border-radius: 8px; padding: 20px; text-align: center; margin: 0 0 24px 0;">
            <span style="font-family: 'Courier New', monospace; font-size: 36px; letter-spacing: 8px; color: #e8943e; font-weight: bold;">
                {code}
            </span>
        </div>
        <p style="font-size: 14px; color: #999; line-height: 1.5; margin: 0 0 12px 0;">
            This code expires in 15 minutes.
        </p>
        <p style="font-size: 14px; color: #999; line-height: 1.5; margin: 0;">
            If you didn't request a password reset, ignore this email — your account is still secure and no action is needed.
        </p>
    </div>
    """

    try:
        result = resend.Emails.send({
            "from":    "Kafka Agent <onboarding@resend.dev>",
            "to":      to_email,
            "subject": "Reset your Kafka Agent password",
            "html":    html,
        })
        if result and (getattr(result, "id", None) or (isinstance(result, dict) and result.get("id"))):
            return code, True
        return code, True
    except Exception as e:
        print(f"[EMAIL ERROR] Failed to send reset code to {to_email}: {e}")
        return code, False
