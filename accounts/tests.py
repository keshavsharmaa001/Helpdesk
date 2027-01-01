from django.urls import reverse
from rest_framework.test import APITestCase

from .models import User


class AuthTests(APITestCase):
    data = {"username": "asha", "email": "asha@example.com", "password": "Blue-Kettle-42"}

    def register(self, **changes):
        return self.client.post(reverse("register"), {**self.data, **changes})

    def login(self):
        return self.client.post(
            reverse("login"),
            {"username": self.data["username"], "password": self.data["password"]},
        )

    def test_register_ignores_role_and_hides_password(self):
        response = self.register(role="ADMIN", is_staff=True, is_superuser=True)
        self.assertEqual(response.status_code, 201)
        self.assertNotIn("password", response.data)
        user = User.objects.get(username="asha")
        self.assertEqual(user.role, User.Role.CLIENT)
        self.assertFalse(user.is_staff or user.is_superuser)
        self.assertTrue(user.check_password(self.data["password"]))

    def test_register_rejects_same_email_in_different_case(self):
        self.register()
        response = self.register(username="other", email="ASHA@Example.com")
        self.assertEqual(response.status_code, 400)
        self.assertIn("email", response.data)

    def test_register_rejects_weak_password(self):
        response = self.register(password="12345678")
        self.assertEqual(response.status_code, 400)
        self.assertIn("password", response.data)

    def test_login_token_works_on_me(self):
        self.register()
        token = self.login().data["access"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
        response = self.client.get(reverse("me"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["username"], "asha")
        self.assertEqual(response.data["role"], "CLIENT")

    def test_login_rejects_wrong_password(self):
        self.register()
        response = self.client.post(
            reverse("login"), {"username": "asha", "password": "wrong"}
        )
        self.assertEqual(response.status_code, 401)

    def test_refresh_returns_new_access_token(self):
        self.register()
        refresh = self.login().data["refresh"]
        response = self.client.post(reverse("refresh"), {"refresh": refresh})
        self.assertEqual(response.status_code, 200)
        self.assertIn("access", response.data)

    def test_me_needs_login(self):
        self.assertEqual(self.client.get(reverse("me")).status_code, 401)
