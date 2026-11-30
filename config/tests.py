from django.core.exceptions import PermissionDenied
from django.test import SimpleTestCase, override_settings
from django.urls import path, reverse

from config.urls import urlpatterns as project_urlpatterns


def forbidden_view(request):
    raise PermissionDenied


urlpatterns = [
    *project_urlpatterns,
    path("test-forbidden/", forbidden_view),
]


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