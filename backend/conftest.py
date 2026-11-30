import pytest

from backend.users.models import User
from backend.users.tests.factories import UserFactory


@pytest.fixture(autouse=True)
def _media_storage(settings, tmpdir) -> None:
    settings.MEDIA_ROOT = tmpdir.strpath


@pytest.fixture(autouse=True)
def _registration_policy_cache():
    # The cached policy must not outlive the test (and its rolled-back settings row).
    from django.core.cache import cache

    from backend.system.services.registration import CACHE_KEY

    cache.delete(CACHE_KEY)
    yield
    cache.delete(CACHE_KEY)


@pytest.fixture
def user(db) -> User:
    return UserFactory.create()
