from __future__ import annotations

import typing

from allauth.account import app_settings as account_settings
from allauth.account.adapter import DefaultAccountAdapter
from allauth.socialaccount.adapter import DefaultSocialAccountAdapter
from django.conf import settings

if typing.TYPE_CHECKING:
    from allauth.socialaccount.models import SocialLogin
    from django.contrib.auth.models import AbstractBaseUser
    from django.http import HttpRequest

    from backend.users.models import User


class AccountAdapter(DefaultAccountAdapter):
    def is_open_for_signup(self, request: HttpRequest) -> bool:
        from backend.system.services import registration

        if registration.registration_open():
            return True
        # Registration is closed: an administrator's co-author invite link, previewed in
        # this visitor's session, still lets its holder register (backend.coauthors).
        from backend.coauthors.services import signup_allowed_by_invite

        return signup_allowed_by_invite(request)

    def clean_email(self, email: str) -> str:
        """Enforce the staff allow-list on sign-up and on adding an address (System → Registration)."""
        from django import forms

        from backend.coauthors.services import signup_allowed_by_invite
        from backend.system.services import registration

        email = super().clean_email(email)
        if registration.email_allowed(email):
            return email
        # An administrator's invite link lets its holder register with any address.
        request = getattr(self, "request", None)
        if request is not None and signup_allowed_by_invite(request):
            return email
        msg = "This email address can't be used to register here. Ask an administrator."
        raise forms.ValidationError(msg)

    def login(self, request: HttpRequest, user: AbstractBaseUser) -> None:
        super().login(request, user)
        remember = getattr(request, "_remember_me", None)
        if remember is None:
            remember = account_settings.SESSION_REMEMBER
        if remember is None:
            remember = True
        if remember:
            request.session.set_expiry(settings.SESSION_COOKIE_AGE)
        else:
            request.session.set_expiry(0)

    def logout(self, request: HttpRequest) -> None:
        super().logout(request)
        request.session.set_expiry(0)


class SocialAccountAdapter(DefaultSocialAccountAdapter):
    def is_open_for_signup(
        self,
        request: HttpRequest,
        sociallogin: SocialLogin,
    ) -> bool:
        from backend.system.services import registration

        return registration.registration_open() and registration.email_allowed(getattr(sociallogin.user, "email", ""))

    def populate_user(
        self,
        request: HttpRequest,
        sociallogin: SocialLogin,
        data: dict[str, typing.Any],
    ) -> User:
        """
        Populates user information from social provider info.

        See: https://docs.allauth.org/en/latest/socialaccount/advanced.html#creating-and-populating-user-instances
        """
        user = super().populate_user(request, sociallogin, data)
        if not user.name:
            if name := data.get("name"):
                user.name = name
            elif first_name := data.get("first_name"):
                user.name = first_name
                if last_name := data.get("last_name"):
                    user.name += f" {last_name}"
        return user
