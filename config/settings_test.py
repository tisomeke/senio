"""Settings for the test run: files stay in memory, S3 is not used."""

from .settings import *  # noqa: F401, F403

STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
    "staticfiles": {
        "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage",
    },
}
