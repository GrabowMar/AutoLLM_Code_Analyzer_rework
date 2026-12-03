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
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import DatabaseError

from backend.system.models import RegistrationSettings

logger = logging.getLogger(__name__)

MAX_ENTRIES = 1000
CACHE_KEY = "system:registration-policy:v1"
CACHE_TTL_S = 30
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


def _entries(row: RegistrationSettings | None) -> list[str]:
    return [e for e in (row.allowed_emails.split("\n") if row else []) if e]


def _policy() -> tuple[bool | None, tuple[str, ...]]:
    """(saved switch or None, allow-list), cached: allauth asks on every signed-out session poll,
    so a warm check must not touch the database. ``update_settings`` drops the cache; the TTL
    bounds staleness in processes with their own local-memory cache."""
    cached = cache.get(CACHE_KEY)
    if cached is not None:
        return cached
    try:
        row = RegistrationSettings.objects.filter(pk=1).first()
    except DatabaseError:  # table not migrated yet: fall back to the environment
        logger.warning("Registration settings unavailable; using DJANGO_ACCOUNT_ALLOW_REGISTRATION", exc_info=True)
        return None, ()
    policy = (row.registration_open if row else None, tuple(_entries(row)))
    cache.set(CACHE_KEY, policy, CACHE_TTL_S)
    return policy


def _environment_default() -> bool:
    return bool(getattr(settings, "ACCOUNT_ALLOW_REGISTRATION", True))


def registration_open() -> bool:
    """The sign-up switch (allow-list aside): the staff choice, else the environment default."""
    saved = _policy()[0]
    return _environment_default() if saved is None else saved


def unrestricted() -> bool:
    """Open to any address: the switch is on and the allow-list is empty."""
    return registration_open() and not _policy()[1]


def email_allowed(email: str) -> bool:
    """Whether *email* passes the allow-list (always True while it is empty)."""
    entries = _policy()[1]
    if not entries:
        return True
    address = (email or "").strip().lower()
    _local, at, domain = address.rpartition("@")
    return bool(at) and (address in entries or f"@{domain}" in entries)


def settings_dict(row: RegistrationSettings | None = None) -> dict[str, Any]:
    if row is None:
        row = RegistrationSettings.objects.select_related("updated_by").filter(pk=1).first()
    saved = row.registration_open if row else None
    return {
        "registration_open": _environment_default() if saved is None else saved,
        "registration_open_setting": saved,
        "environment_default": _environment_default(),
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
    cache.delete(CACHE_KEY)
    return settings_dict(row)
