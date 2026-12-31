"""Settings for pytest, so the tests run without any environment set up."""

import os

os.environ.setdefault("DJANGO_DEBUG", "1")

from .settings import *  # noqa: E402, F403
