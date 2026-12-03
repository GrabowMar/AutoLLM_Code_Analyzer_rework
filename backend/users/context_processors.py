def allauth_settings(request):
    """Expose some settings from django-allauth in templates."""
    from backend.system.services import registration

    return {
        "ACCOUNT_ALLOW_REGISTRATION": registration.registration_open(),
    }
