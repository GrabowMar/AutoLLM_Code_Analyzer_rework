"""Registration policy: the staff switch, the email allow-list, and their effect on real sign-ups."""

from __future__ import annotations

import json

import pytest
from django.core.exceptions import ValidationError
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext

from backend.system.models import RegistrationSettings
from backend.system.services import registration
from backend.users.models import User
from backend.users.tests.factories import UserFactory
from config.settings.base import build_headless_frontend_urls

pytestmark = pytest.mark.django_db

ALLAUTH = "/_allauth/browser/v1"
ORIGIN = "https://lab.example.org"
PASSWORD = "A-long-signup-password-472!"  # noqa: S105 - test credential


def _set(**changes):
    return registration.update_settings(changes)


# --- policy ---------------------------------------------------------------


def test_switch_follows_the_environment_until_staff_choose(settings):
    settings.ACCOUNT_ALLOW_REGISTRATION = False
    assert registration.registration_open() is False
    _set(registration_open=True)
    assert registration.registration_open() is True
    _set(registration_open=None)  # back to the environment default
    assert registration.registration_open() is False


def test_allow_list_matches_addresses_and_whole_domains():
    _set(allowed_emails="Ana@Uni.edu\n@lab.org, @lab.org")
    assert RegistrationSettings.objects.get(pk=1).allowed_emails == "ana@uni.edu\n@lab.org"
    assert registration.email_allowed("ana@uni.edu")
    assert registration.email_allowed("ANA@UNI.EDU")
    assert registration.email_allowed("bob@lab.org")
    assert not registration.email_allowed("bob@uni.edu")
    assert not registration.email_allowed("bob@sub.lab.org")  # subdomains are not included
    assert not registration.email_allowed("lab.org")
    assert not registration.email_allowed("")


def test_empty_allow_list_allows_any_address():
    assert registration.email_allowed("anyone@anywhere.io")
    _set(allowed_emails="")
    assert registration.email_allowed("anyone@anywhere.io")
    assert registration.unrestricted() is (registration.registration_open())


def test_invalid_entries_are_rejected_and_nothing_is_saved():
    _set(allowed_emails="@ok.org")
    with pytest.raises(ValidationError):
        _set(allowed_emails="@ok.org\nnot-an-email\n@bad_domain")
    assert RegistrationSettings.objects.get(pk=1).allowed_emails == "@ok.org"


def test_unrestricted_needs_open_switch_and_empty_list():
    _set(registration_open=True)
    assert registration.unrestricted()
    _set(allowed_emails="@lab.org")
    assert not registration.unrestricted()
    _set(allowed_emails="", registration_open=False)
    assert not registration.unrestricted()


def test_a_warm_check_makes_no_query_and_a_save_applies_at_once():
    _set(allowed_emails="@lab.org")
    registration.email_allowed("x@lab.org")  # warm the cache
    with CaptureQueriesContext(connection) as context:
        assert registration.registration_open() in (True, False)
        assert registration.email_allowed("x@lab.org")
    assert context.captured_queries == []  # allauth asks on every signed-out poll

    _set(allowed_emails="@other.org")
    assert not registration.email_allowed("x@lab.org")


# --- real sign-ups through allauth headless --------------------------------


@pytest.fixture
def browser(settings):
    settings.ACCOUNT_ALLOW_REGISTRATION = True
    settings.ACCOUNT_EMAIL_VERIFICATION = "mandatory"
    settings.ACCOUNT_RATE_LIMITS = False
    settings.ALLOWED_HOSTS = ["lab.example.org"]
    settings.HEADLESS_FRONTEND_URLS = build_headless_frontend_urls(ORIGIN)
    return Client(enforce_csrf_checks=True, headers={"host": "lab.example.org"})


def _signup(browser, settings, email):
    browser.get(f"{ALLAUTH}/config", secure=True)
    return browser.post(
        f"{ALLAUTH}/auth/signup",
        data={"email": email, "password": PASSWORD},
        content_type="application/json",
        secure=True,
        HTTP_ORIGIN=ORIGIN,
        HTTP_X_CSRFTOKEN=browser.cookies[settings.CSRF_COOKIE_NAME].value,
    )


def test_signup_with_a_listed_address_goes_through(browser, settings, mailoutbox):
    _set(allowed_emails="@lab.org")
    response = _signup(browser, settings, "new@lab.org")
    assert response.status_code == 401  # created, waiting for email verification
    assert User.objects.filter(email="new@lab.org").exists()
    assert len(mailoutbox) == 1


def test_signup_with_an_unlisted_address_is_refused(browser, settings, mailoutbox):
    _set(allowed_emails="@lab.org\nana@uni.edu")
    response = _signup(browser, settings, "intruder@elsewhere.com")
    assert response.status_code == 400
    assert any(e.get("param") == "email" for e in response.json()["errors"])
    assert not User.objects.filter(email="intruder@elsewhere.com").exists()
    assert not mailoutbox


def test_staff_switch_overrides_the_environment(browser, settings, mailoutbox):
    _set(registration_open=False)  # environment says open (fixture)
    response = _signup(browser, settings, "new@lab.org")
    assert response.status_code == 403
    assert not User.objects.filter(email="new@lab.org").exists()

    settings.ACCOUNT_ALLOW_REGISTRATION = False
    _set(registration_open=True)  # environment says closed
    response = _signup(browser, settings, "new@lab.org")
    assert response.status_code == 401
    assert User.objects.filter(email="new@lab.org").exists()


# --- staff API --------------------------------------------------------------


def _client(user):
    c = Client()
    c.force_login(user)
    return c


def test_api_is_staff_only():
    member = _client(UserFactory(is_staff=False))
    assert member.get("/api/system/registration").status_code == 403
    assert member.patch("/api/system/registration", "{}", content_type="application/json").status_code == 403


def test_api_reads_and_updates_the_policy(settings):
    settings.ACCOUNT_ALLOW_REGISTRATION = True
    staff = UserFactory(is_staff=True)
    c = _client(staff)

    data = c.get("/api/system/registration").json()
    assert data == {
        "registration_open": True,
        "registration_open_setting": None,
        "environment_default": True,
        "allowed_emails": [],
        "updated_at": None,
        "updated_by": None,
    }

    body = json.dumps({"registration_open": False, "allowed_emails": ["@Lab.org", "ana@uni.edu"]})
    data = c.patch("/api/system/registration", body, content_type="application/json").json()
    assert data["registration_open"] is False
    assert data["registration_open_setting"] is False
    assert data["allowed_emails"] == ["@lab.org", "ana@uni.edu"]
    assert data["updated_by"] == staff.email

    # Explicit null hands the switch back to the environment; the list is untouched.
    body = json.dumps({"registration_open": None})
    data = c.patch("/api/system/registration", body, content_type="application/json").json()
    assert data["registration_open"] is True
    assert data["registration_open_setting"] is None
    assert data["allowed_emails"] == ["@lab.org", "ana@uni.edu"]


def test_api_rejects_invalid_entries():
    c = _client(UserFactory(is_staff=True))
    body = json.dumps({"allowed_emails": "nope"})
    response = c.patch("/api/system/registration", body, content_type="application/json")
    assert response.status_code == 422
    assert "nope" in response.json()["detail"]
