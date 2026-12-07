import io

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from .models import User

PASSWORD = "Str0ng!Pass99"


def make_image(fmt="PNG", size=(800, 600)):
    buffer = io.BytesIO()
    Image.new("RGB", size, (180, 85, 45)).save(buffer, fmt)
    return buffer.getvalue()


class AccountTests(TestCase):
    def setUp(self):
        self.artisan = User.objects.create_user("maria", "maria@example.com", PASSWORD, first_name="Maria", last_name="Santos")
        self.admin = User.objects.create_user("boss", "boss@example.com", PASSWORD, role=User.Role.ADMIN)

    def reg(self, **over):
        data = {"username": "juan", "first_name": "Juan", "last_name": "Cruz", "email": "juan@example.com",
                "password1": PASSWORD, "password2": PASSWORD}
        data.update(over)
        return self.client.post(reverse("register"), data)

    @override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.PBKDF2PasswordHasher"])
    def test_register_success_hashes_password_and_assigns_artisan(self):
        r = self.reg()
        self.assertRedirects(r, reverse("dashboard"), fetch_redirect_response=False)
        user = User.objects.get(username="juan")
        self.assertEqual(user.role, User.Role.ARTISAN)
        self.assertTrue(user.password.startswith("pbkdf2_"))
        self.assertNotIn(PASSWORD, user.password)

    def test_register_validation(self):
        for bad in ({"password2": "nope"}, {"email": "not-an-email"}, {"email": "MARIA@example.com"},
                    {"username": "Maria"}, {"first_name": ""}, {"password1": "12345678", "password2": "12345678"}):
            r = self.reg(**bad)
            self.assertEqual(r.status_code, 200, bad)
            self.assertFalse(User.objects.filter(username="juan").exists(), bad)

    def test_register_cannot_set_role(self):
        self.reg(role="admin", is_superuser="on")
        self.assertEqual(User.objects.get(username="juan").role, User.Role.ARTISAN)

    def test_login_and_logout(self):
        r = self.client.post(reverse("login"), {"username": "maria", "password": PASSWORD})
        self.assertRedirects(r, reverse("dashboard"), fetch_redirect_response=False)
        self.client.get(reverse("logout"))
        self.assertEqual(self.client.get(reverse("profile")).status_code, 200)
        self.client.post(reverse("logout"))
        self.assertEqual(self.client.get(reverse("profile")).status_code, 302)

    def test_invalid_login_shows_error(self):
        r = self.client.post(reverse("login"), {"username": "maria", "password": "wrong"})
        self.assertContains(r, "Invalid username/email or password")

    def test_login_with_email(self):
        self.assertTrue(self.client.login(username="maria@example.com", password=PASSWORD))

    def test_login_next_cannot_redirect_off_site(self):
        r = self.client.post(reverse("login") + "?next=https://evil.example.com/", {"username": "maria", "password": PASSWORD})
        self.assertNotIn("evil.example.com", r["Location"])

    def test_protected_pages_redirect_when_logged_out(self):
        for name in ("dashboard", "artisan_dashboard", "admin_dashboard", "profile", "profile_edit", "profile_photo"):
            r = self.client.get(reverse(name))
            self.assertEqual(r.status_code, 302, name)
            self.assertIn("/login/", r["Location"])

    def test_role_dashboards(self):
        self.client.login(username="maria", password=PASSWORD)
        self.assertRedirects(self.client.get(reverse("dashboard")), reverse("artisan_dashboard"))
        self.assertRedirects(self.client.get(reverse("admin_dashboard")), reverse("artisan_dashboard"))
        self.client.logout()
        self.client.login(username="boss", password=PASSWORD)
        self.assertRedirects(self.client.get(reverse("dashboard")), reverse("admin_dashboard"))
        self.assertRedirects(self.client.get(reverse("artisan_dashboard")), reverse("admin_dashboard"))

    def test_profile_edit_updates_only_own_record(self):
        self.client.login(username="maria", password=PASSWORD)
        r = self.client.post(reverse("profile_edit"), {"first_name": "  Mia ", "last_name": "Santos",
                             "email": "Mia@example.com", "contact_number": "0917 123 4567", "business_name": "Mia  Crafts"})
        self.assertRedirects(r, reverse("profile"))
        self.artisan.refresh_from_db()
        self.assertEqual(self.artisan.first_name, "Mia")
        self.assertEqual(self.artisan.email, "mia@example.com")
        self.assertEqual(self.artisan.business_name, "Mia Crafts")
        self.admin.refresh_from_db()
        self.assertEqual(self.admin.email, "boss@example.com")

    def test_profile_validation(self):
        self.client.login(username="maria", password=PASSWORD)
        base = {"first_name": "M", "last_name": "S", "email": "maria@example.com"}
        for bad in ({"email": "boss@example.com"}, {"email": "bad"}, {"first_name": "   "}, {"contact_number": "abc"}):
            self.assertEqual(self.client.post(reverse("profile_edit"), {**base, **bad}).status_code, 200, bad)

    def test_cannot_self_assign_admin_role(self):
        self.client.login(username="maria", password=PASSWORD)
        self.client.post(reverse("profile_edit"), {"first_name": "M", "last_name": "S", "email": "maria@example.com", "role": "admin"})
        self.artisan.refresh_from_db()
        self.assertEqual(self.artisan.role, User.Role.ARTISAN)

    def test_photo_upload_is_stored_in_database_and_served(self):
        self.client.login(username="maria", password=PASSWORD)
        data = {"first_name": "Maria", "last_name": "Santos", "email": "maria@example.com",
                "photo": SimpleUploadedFile("me.png", make_image(), content_type="image/png")}
        self.assertRedirects(self.client.post(reverse("profile_edit"), data), reverse("profile"))
        self.artisan.refresh_from_db()
        self.assertTrue(self.artisan.has_photo)
        stored = Image.open(io.BytesIO(bytes(self.artisan.photo_data)))
        self.assertEqual(stored.format, "JPEG")
        self.assertLessEqual(max(stored.size), 512)
        r = self.client.get(reverse("profile_photo"))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r["Content-Type"], "image/jpeg")

    def test_photo_must_be_a_real_image(self):
        self.client.login(username="maria", password=PASSWORD)
        data = {"first_name": "Maria", "last_name": "Santos", "email": "maria@example.com",
                "photo": SimpleUploadedFile("evil.png", b"not really an image", content_type="image/png")}
        self.assertEqual(self.client.post(reverse("profile_edit"), data).status_code, 200)
        self.artisan.refresh_from_db()
        self.assertFalse(self.artisan.has_photo)

    def test_photo_too_large_is_rejected(self):
        self.client.login(username="maria", password=PASSWORD)
        big = SimpleUploadedFile("big.jpg", b"\xff\xd8" + b"0" * (3 * 1024 * 1024), content_type="image/jpeg")
        data = {"first_name": "Maria", "last_name": "Santos", "email": "maria@example.com", "photo": big}
        self.assertEqual(self.client.post(reverse("profile_edit"), data).status_code, 200)
        self.artisan.refresh_from_db()
        self.assertFalse(self.artisan.has_photo)

    def test_remove_photo(self):
        self.artisan.photo_data = make_image("JPEG")
        self.artisan.save()
        self.client.login(username="maria", password=PASSWORD)
        self.client.post(reverse("profile_edit"), {"first_name": "Maria", "last_name": "Santos",
                         "email": "maria@example.com", "remove_photo": "on"})
        self.artisan.refresh_from_db()
        self.assertFalse(self.artisan.has_photo)
        self.assertEqual(self.client.get(reverse("profile_photo")).status_code, 404)

    def test_users_only_get_their_own_photo(self):
        self.admin.photo_data = make_image("JPEG")
        self.admin.save()
        self.client.login(username="maria", password=PASSWORD)
        self.assertEqual(self.client.get(reverse("profile_photo")).status_code, 404)