import pytest
from django.core.cache import cache

from .fake_services import FakeServices


@pytest.fixture
def services(monkeypatch):
    """Replace every outside call. Set ``services.weather`` to choose the weather."""
    cache.clear()
    fake = FakeServices()
    for module in ("routing", "weather", "geocoding"):
        monkeypatch.setattr(f"planner.{module}.fetch_json", fake)
    return fake
