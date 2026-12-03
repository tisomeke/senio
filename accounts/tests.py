"""Registration, login, logout and access control tests."""

from urllib.parse import quote

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

PASSWORD = "StrongPass-2026"


def login_url_with_next(target):
    return f"{reverse('accounts:login')}?next={quote(target)}"


class SignUpTests(TestCase):
    def test_signup_page_is_available(self):
        response = self.client.get(reverse("accounts:signup"))

        self.assertEqual(response.status_code, 200)

    def test_signup_creates_user_and_redirects_to_login(self):
        response = self.client.post(
            reverse("accounts:signup"),
            {
                "username": "student",
                "password1": PASSWORD,
                "password2": PASSWORD,
            },
        )

        self.assertRedirects(response, reverse("accounts:login"))
        self.assertTrue(
            get_user_model().objects.filter(username="student").exists()
        )

    def test_signup_rejects_weak_password(self):
        response = self.client.post(
            reverse("accounts:signup"),
            {
                "username": "student",
                "password1": "12345678",
                "password2": "12345678",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(
            get_user_model().objects.filter(username="student").exists()
        )

    def test_signup_rejects_taken_username(self):
        get_user_model().objects.create_user(
            username="student",
            password=PASSWORD,
        )

        response = self.client.post(
            reverse("accounts:signup"),
            {
                "username": "student",
                "password1": PASSWORD,
                "password2": PASSWORD,
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            get_user_model().objects.filter(username="student").count(),
            1,
        )

    def test_signup_keeps_next_page(self):
        target = reverse("materials:material-upload")
        response = self.client.post(
            reverse("accounts:signup"),
            {
                "username": "student",
                "password1": PASSWORD,
                "password2": PASSWORD,
                "next": target,
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], login_url_with_next(target))


class LoginTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(
            username="student",
            password=PASSWORD,
        )

    def test_login_page_is_available(self):
        response = self.client.get(reverse("accounts:login"))

        self.assertEqual(response.status_code, 200)

    def test_login_redirects_to_home(self):
        response = self.client.post(
            reverse("accounts:login"),
            {"username": "student", "password": PASSWORD},
        )

        self.assertRedirects(response, reverse("home"))

    def test_login_with_wrong_password_stays_on_page(self):
        response = self.client.post(
            reverse("accounts:login"),
            {"username": "student", "password": "wrong-password"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_login_returns_to_requested_page(self):
        target = reverse("materials:material-upload")
        response = self.client.post(
            login_url_with_next(target),
            {"username": "student", "password": PASSWORD},
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], target)


class LogoutTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(
            username="student",
            password=PASSWORD,
        )

    def test_logout_requires_post(self):
        self.client.force_login(self.user)

        response = self.client.get(reverse("accounts:logout"))

        self.assertEqual(response.status_code, 405)

    def test_logout_redirects_home_and_clears_session(self):
        self.client.force_login(self.user)

        response = self.client.post(reverse("accounts:logout"))

        self.assertRedirects(response, reverse("home"))
        self.assertNotIn("_auth_user_id", self.client.session)


class ProtectedPageTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(
            username="student",
            password=PASSWORD,
        )

    def test_guest_is_redirected_to_login(self):
        target = reverse("materials:material-upload")

        response = self.client.get(target)

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], login_url_with_next(target))

    def test_authenticated_user_opens_page(self):
        self.client.force_login(self.user)

        response = self.client.get(reverse("materials:material-upload"))

        self.assertEqual(response.status_code, 200)


class NavigationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(
            username="student",
            password=PASSWORD,
        )

    def test_guest_sees_login_and_signup_links(self):
        profile = reverse("accounts:profile")
        self.assertContains(self.client.get(reverse("home")), f'href="{profile}"')
        response = self.client.get(profile)
        for field in ("university", "institute", "program"):
            self.assertContains(response, f'<select name="{field}"')

        self.assertContains(response, reverse("accounts:login"))
        self.assertContains(response, reverse("accounts:signup"))

    def test_authenticated_user_sees_username_and_logout(self):
        self.client.force_login(self.user)

        response = self.client.get(reverse("accounts:profile"))

        self.assertContains(response, "student")
        self.assertContains(response, reverse("accounts:logout"))
