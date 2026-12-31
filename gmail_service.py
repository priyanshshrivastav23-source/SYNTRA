import base64
import html
import logging
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Any

from fastapi import HTTPException
from google.auth.exceptions import RefreshError
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from rbac import get_google_connection_status, load_user_credentials

logger = logging.getLogger("syntra.gmail")

GMAIL_SEND_SCOPE = "https://www.googleapis.com/auth/gmail.send"

INVITATION_TEMPLATES: dict[str, dict[str, str]] = {
    "professional": {
        "id": "professional",
        "label": "Professional",
        "description": "Clear, balanced business invitation",
        "subject": "Invitation to Join {team_name} on Syntra",
        "greeting_named": "Hello {employee_name},",
        "greeting_generic": "Hello there,",
        "body": (
            "{greeting}\n\n"
            "You have been invited to join the {team_name} team at {organization_name} on Syntra.\n\n"
            "Your team will be managed by {manager_name}.\n\n"
            "Use the invitation code below to join your team:\n\n"
            "{invitation_code}\n\n"
            "This code expires on {expiry_date} and can only be used once. "
            "Sign in using your invited email address ({recipient_email}).\n\n"
            "We look forward to having you onboard.\n\n"
            "Regards,\n"
            "{admin_name}\n"
            "{organization_name}"
        ),
    },
    "friendly": {
        "id": "friendly",
        "label": "Friendly and Welcoming",
        "description": "Warm, upbeat team welcome",
        "subject": "Welcome to {team_name} – Join Us on Syntra!",
        "greeting_named": "Hi {employee_name},",
        "greeting_generic": "Hi there,",
        "body": (
            "{greeting}\n\n"
            "Great news! You've been invited to become a member of {team_name} at {organization_name}.\n\n"
            "Your Manager, {manager_name}, and your teammates are looking forward to working with you.\n\n"
            "To get started, enter this invitation code in Syntra:\n\n"
            "{invitation_code}\n\n"
            "Sign in using {recipient_email}. This single-use code is valid until {expiry_date}.\n\n"
            "Welcome aboard!\n\n"
            "Best,\n"
            "{admin_name}"
        ),
    },
    "short_direct": {
        "id": "short_direct",
        "label": "Short and Direct",
        "description": "Concise invitation with clear next steps",
        "subject": "Your Syntra Team Invitation",
        "greeting_named": "Hi {employee_name},",
        "greeting_generic": "Hi there,",
        "body": (
            "{greeting}\n\n"
            "You have been invited to join {team_name} at {organization_name}.\n\n"
            "Manager: {manager_name}\n\n"
            "Your invitation code:\n"
            "{invitation_code}\n\n"
            "Open Syntra, sign in using your invited email address ({recipient_email}), "
            "and enter this code to join your team. Valid until {expiry_date}.\n\n"
            "Regards,\n"
            "Syntra Team"
        ),
    },
    "formal_corporate": {
        "id": "formal_corporate",
        "label": "Formal Corporate",
        "description": "Executive onboarding notice",
        "subject": "Official Team Invitation – {organization_name}",
        "greeting_named": "Dear {employee_name},",
        "greeting_generic": "Hello there,",
        "body": (
            "{greeting}\n\n"
            "On behalf of {organization_name}, you are invited to join the {team_name} team "
            "on the Syntra Meeting Intelligence Platform.\n\n"
            "Your designated Manager is {manager_name}.\n\n"
            "Please use the following invitation code to complete your onboarding:\n\n"
            "{invitation_code}\n\n"
            "This invitation is valid until {expiry_date} and must be accepted using {recipient_email}.\n\n"
            "We look forward to your participation.\n\n"
            "Sincerely,\n"
            "{admin_name}\n"
            "{organization_name}"
        ),
    },
}


def list_invitation_templates() -> list[dict[str, str]]:
    return [
        {
            "id": tpl["id"],
            "label": tpl["label"],
            "description": tpl["description"],
            "subject": tpl["subject"],
            "greeting_named": tpl["greeting_named"],
            "greeting_generic": tpl["greeting_generic"],
            "body": tpl["body"],
        }
        for tpl in INVITATION_TEMPLATES.values()
    ]


def render_invitation_email(
    template_id: str,
    *,
    employee_name: str | None,
    team_name: str,
    organization_name: str,
    manager_name: str | None,
    admin_name: str,
    invitation_code: str,
    expiry_date: str,
    recipient_email: str,
) -> dict[str, str]:
    tpl = INVITATION_TEMPLATES.get(template_id) or INVITATION_TEMPLATES["professional"]
    clean_name = (employee_name or "").strip()
    greeting = (
        tpl["greeting_named"].format(employee_name=clean_name)
        if clean_name
        else tpl["greeting_generic"]
    )
    manager_line = (manager_name or "").strip() or "To be assigned by your organization Admin"

    ctx = {
        "greeting": greeting,
        "employee_name": clean_name or "there",
        "team_name": team_name,
        "organization_name": organization_name,
        "manager_name": manager_line,
        "admin_name": admin_name,
        "invitation_code": invitation_code,
        "expiry_date": expiry_date,
        "recipient_email": recipient_email,
    }

    subject = tpl["subject"].format(**ctx)
    text_body = tpl["body"].format(**ctx)

    # Render clean, safe HTML matching Syntra's brand palette.
    escaped_body_html = html.escape(text_body).replace(
        html.escape(invitation_code),
        (
            f'<span style="display:inline-block; margin:4px 0; padding:10px 18px; '
            f'background:#eff6ff; border:1px solid #bfdbfe; border-radius:10px; '
            f'font-family:ui-monospace,SFMono-Regular,Menlo,monospace; font-size:18px; '
            f'font-weight:700; letter-spacing:0.08em; color:#1d4ed8;">'
            f'{html.escape(invitation_code)}</span>'
        ),
    ).replace("\n", "<br/>")

    html_body = f"""\
<!doctype html>
<html>
  <body style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Arial, sans-serif; background:#f5f6f8; padding:32px; color:#0f172a;">
    <div style="max-width:560px; margin:0 auto; background:#ffffff; border:1px solid #e6e8ec; border-radius:16px; padding:32px;">
      <div style="font-size:18px; font-weight:700; color:#0f172a; margin-bottom:20px;">
        <span style="display:inline-block; width:10px; height:10px; border-radius:999px; background:#2563eb; margin-right:8px;"></span>
        Syntra
      </div>
      <div style="font-size:14px; line-height:1.65; color:#334155;">
        {escaped_body_html}
      </div>
      <hr style="border:none; border-top:1px solid #e2e8f0; margin:24px 0 16px 0;" />
      <p style="font-size:11px; line-height:1.5; color:#64748b; margin:0;">
        Sent individually to <strong>{html.escape(recipient_email)}</strong> via Syntra.
        If you were not expecting this invitation, you can safely ignore this email.
      </p>
    </div>
  </body>
</html>
"""
    return {
        "template_id": tpl["id"],
        "subject": subject,
        "text_body": text_body,
        "html_body": html_body,
    }


def send_team_invitation_email(
    sender_google_email: str,
    sender_name: str,
    recipient_email: str,
    organization_name: str,
    team_name: str,
    manager_name: str | None,
    invitation_code: str,
    expires_at_formatted: str,
    template_id: str = "professional",
    employee_name: str | None = None,
    invite_url: str | None = None,
) -> dict[str, Any]:
    """Send one personalized invitation email per recipient via the official Gmail API.

    Never fakes success: if gmail.send consent is missing or Gmail returns an error,
    returns `{sent: False, needs_gmail_consent: bool, error: str}`.
    """
    status = get_google_connection_status(sender_google_email)
    if not status["connected"]:
        return {
            "sent": False,
            "needs_gmail_consent": True,
            "error": "Admin Google account is not connected.",
        }
    if not status["has_gmail_send_scope"]:
        return {
            "sent": False,
            "needs_gmail_consent": True,
            "error": "Gmail sending permission (gmail.send) has not been granted yet.",
        }

    try:
        creds = load_user_credentials(sender_google_email, required_scopes=[GMAIL_SEND_SCOPE])
    except HTTPException as exc:
        return {
            "sent": False,
            "needs_gmail_consent": exc.status_code in (401, 403),
            "error": str(exc.detail),
        }

    rendered = render_invitation_email(
        template_id,
        employee_name=employee_name,
        team_name=team_name,
        organization_name=organization_name,
        manager_name=manager_name,
        admin_name=sender_name,
        invitation_code=invitation_code,
        expiry_date=expires_at_formatted,
        recipient_email=recipient_email,
    )

    msg = MIMEMultipart("alternative")
    msg["To"] = recipient_email
    msg["From"] = sender_google_email
    msg["Subject"] = rendered["subject"]
    msg.attach(MIMEText(rendered["text_body"], "plain", "utf-8"))
    msg.attach(MIMEText(rendered["html_body"], "html", "utf-8"))

    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode("utf-8")

    try:
        service = build("gmail", "v1", credentials=creds, cache_discovery=False)
        sent = service.users().messages().send(userId="me", body={"raw": raw}).execute()
        return {
            "sent": True,
            "needs_gmail_consent": False,
            "message_id": sent.get("id"),
            "template_id": rendered["template_id"],
            "subject": rendered["subject"],
        }
    except RefreshError:
        return {
            "sent": False,
            "needs_gmail_consent": True,
            "error": "Admin Google token expired or was revoked. Please reconnect Gmail.",
        }
    except HttpError as exc:
        code = exc.resp.status if exc.resp is not None else 502
        logger.warning("Gmail API send failed (HTTP %s).", code)
        if code == 403:
            return {
                "sent": False,
                "needs_gmail_consent": True,
                "error": (
                    "Gmail API returned 403 Forbidden. Enable the Gmail API in Google Cloud Console "
                    "and reconnect your Admin Google account with send permission."
                ),
            }
        if code == 429:
            return {
                "sent": False,
                "needs_gmail_consent": False,
                "error": "Gmail API sending quota exceeded. Please retry shortly.",
            }
        return {
            "sent": False,
            "needs_gmail_consent": False,
            "error": f"Gmail API error (HTTP {code}).",
        }
    except Exception as exc:
        logger.exception("Unexpected error sending invitation via Gmail API.")
        return {
            "sent": False,
            "needs_gmail_consent": False,
            "error": f"Unexpected email error ({exc.__class__.__name__}).",
        }
