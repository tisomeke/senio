import os
from unittest.mock import patch

from django.core.exceptions import PermissionDenied
from django.test import SimpleTestCase, override_settings
from django.urls import path, reverse

from config.settings import _env_bool, _env_list
from config.urls import urlpatterns as project_urlpatterns


def forbidden_view(request):
    raise PermissionDenied


urlpatterns = [
    *project_urlpatterns,
    path("test-forbidden/", forbidden_view),
]


class EnvironmentSettingTests(SimpleTestCase):

    def test_env_list_splits_and_strips_values(self):
        with patch.dict(os.environ, {"SENIO_TEST_LIST": " one, , two "}):
            self.assertEqual(_env_list("SENIO_TEST_LIST"), ["one", "two"])

    def test_env_bool_accepts_true_and_false_values(self):
        with patch.dict(os.environ, {"SENIO_TEST_BOOL": " YES "}):
            self.assertTrue(_env_bool("SENIO_TEST_BOOL"))

        with patch.dict(os.environ, {"SENIO_TEST_BOOL": "off"}):
            self.assertFalse(_env_bool("SENIO_TEST_BOOL", default=True))

    def test_env_bool_rejects_invalid_values(self):
        with patch.dict(os.environ, {"SENIO_TEST_BOOL": "sometimes"}):
            with self.assertRaisesRegex(
                ValueError,
                "SENIO_TEST_BOOL must be a boolean value",
            ):
                _env_bool("SENIO_TEST_BOOL")


class PageTests(SimpleTestCase):

    def test_home_page(self):
        response = self.client.get(reverse("home"))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "home.html")
        self.assertTemplateUsed(response, "base.html")

    @override_settings(DEBUG=False)
    def test_404_page(self):
        response = self.client.get("/nonexistent/")

        self.assertEqual(response.status_code, 404)
        self.assertTemplateUsed(response, "404.html")
        self.assertTemplateUsed(response, "base.html")

    @override_settings(DEBUG=False, ROOT_URLCONF="config.tests")
    def test_403_page(self):
        response = self.client.get("/test-forbidden/")

        self.assertEqual(response.status_code, 403)
        self.assertTemplateUsed(response, "403.html")
        self.assertTemplateUsed(response, "base.html")