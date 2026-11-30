"""Who may create an account: the staff-editable registration policy.

The switch falls back to ``settings.ACCOUNT_ALLOW_REGISTRATION`` until a staff
member saves a choice, so the environment variable keeps working as the default.
The allow-list holds full addresses (``ana@uni.edu``) or whole domains
(``@uni.edu``, that domain only, not its subdomains); empty means any address.
"""

from __future__ import annotations

import logging
import re
from typing import Any

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import validate_email

from backend.system.models import RegistrationSettings

logger = logging.getLogger(__name__)

MAX_ENTRIES = 1000
_SPLIT = re.compile(r"[\s,;]+")
_DOMAIN = re.compile(r"^(?=.{1,253}$)([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")


def parse_allowed_emails(raw: str) -> list[str]:
    """Normalise the allow-list text: lowercase, de-duplicated, order kept. Raises ``ValidationError``."""
    entries: list[str] = []
    bad: list[str] = []
    for item in _SPLIT.split((raw or "").strip().lower()):
        if not item or item in entries:
            continue
        if item.startswith("@"):
            ok = bool(_DOMAIN.match(item[1:]))
        else:
            try:
                validate_email(item)
                ok = True
            except ValidationError:
                ok = False
        (entries if ok else bad).append(item)
    if bad:
        shown = ", ".join(bad[:5]) + (" …" if len(bad) > 5 else "")
        raise ValidationError({"allowed_emails": [f"Not an email address or @domain: {shown}"]})
    if len(entries) > MAX_ENTRIES:
        raise ValidationError({"allowed_emails": [f"At most {MAX_ENTRIES} entries"]})
    return entries


def _row() -> RegistrationSettings | None:
    # Read-only on purpose: allauth asks on every signed-out session poll.
    try:
        return RegistrationSettings.objects.filter(pk=1).first()
    except Exception:  # noqa: BLE001 - fall back to the environment if the table is unavailable
        logger.warning("Registration settings unavailable; using DJANGO_ACCOUNT_ALLOW_REGISTRATION", exc_info=True)
        return None


def _is_open(row: RegistrationSettings | None) -> bool:
    if row is None or row.registration_open is None:
        return bool(getattr(settings, "ACCOUNT_ALLOW_REGISTRATION", True))
    return row.registration_open


def _entries(row: RegistrationSettings | None) -> list[str]:
    return [e for e in (row.allowed_emails.split("\n") if row else []) if e]


def registration_open() -> bool:
    """The sign-up switch (allow-list aside)."""
    return _is_open(_row())


def unrestricted() -> bool:
    """Open to any address: the switch is on and the allow-list is empty."""
    row = _row()
    return _is_open(row) and not _entries(row)


def email_allowed(email: str) -> bool:
    """Whether *email* passes the allow-list (always True while it is empty)."""
    entries = _entries(_row())
    if not entries:
        return True
    address = (email or "").strip().lower()
    _local, at, domain = address.rpartition("@")
    return bool(at) and (address in entries or f"@{domain}" in entries)


def settings_dict(row: RegistrationSettings | None = None) -> dict[str, Any]:
    row = row if row is not None else _row()
    return {
        "registration_open": registration_open() if row is None else _is_open(row),
        "registration_open_setting": None if row is None else row.registration_open,
        "environment_default": bool(getattr(settings, "ACCOUNT_ALLOW_REGISTRATION", True)),
        "allowed_emails": _entries(row),
        "updated_at": row.updated_at.isoformat() if row and row.updated_at else None,
        "updated_by": getattr(row.updated_by, "email", None) if row else None,
    }


def update_settings(changes: dict[str, Any], user=None) -> dict[str, Any]:
    """Apply ``registration_open`` (True/False/None = environment default) and/or ``allowed_emails`` (text or list)."""
    row, _created = RegistrationSettings.objects.get_or_create(pk=1)
    if "registration_open" in changes:
        row.registration_open = changes["registration_open"]
    if "allowed_emails" in changes and changes["allowed_emails"] is not None:
        value = changes["allowed_emails"]
        row.allowed_emails = "\n".join(value) if isinstance(value, list | tuple) else str(value)
    row.updated_by = user if getattr(user, "pk", None) else None
    row.full_clean()
    row.save()
    return settings_dict(row)
