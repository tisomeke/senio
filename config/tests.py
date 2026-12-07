import os
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.test import SimpleTestCase, TestCase, override_settings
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


class PageTests(TestCase):

    def test_home_page(self):
        response = self.client.get(reverse("home"))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "home.html")
        self.assertTemplateUsed(response, "base.html")
        self.assertContains(response, f'href="{reverse("materials:material-upload")}"')
        self.assertContains(response, "Профиль")
        self.assertContains(response, 'id="theme-toggle"')
        self.assertContains(response, f'href="{reverse("accounts:signup")}" class="btn btn-primary">Создать профиль')
        self.assertContains(response, f'href="{reverse("catalog:index")}" class="btn">Перейти в каталог')

    def test_signed_in_home_links_to_profile(self):
        self.client.force_login(get_user_model().objects.create_user(username="student"))
        response = self.client.get(reverse("home"))
        self.assertContains(response, f'href="{reverse("accounts:profile")}" class="btn btn-primary">Открыть профиль')
        self.assertNotContains(response, "Создать профиль")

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
