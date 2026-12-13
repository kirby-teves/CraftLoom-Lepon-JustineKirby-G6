from decimal import Decimal as D
from pathlib import Path

from django.conf import settings
from django.test import Client, TestCase, override_settings
from django.urls import path, reverse

from accounts.models import User
from recipes.models import Product, RecipeItem
from supplies.models import Category, Material


def boom(request):
    raise RuntimeError("simulated crash")


urlpatterns = [path("boom/", boom)]


class SecurityTestBase(TestCase):
    def setUp(self):
        self.maria = User.objects.create_user("maria", "maria@example.com", "x")
        self.juan = User.objects.create_user("juan", "juan@example.com", "x")
        self.admin = User.objects.create_user("boss", "boss@example.com", "x", role=User.Role.ADMIN)
        self.category = Category.objects.create(owner=self.maria, name="Fabric")
        self.material = Material.objects.create(owner=self.maria, name="Clay", unit="kg", unit_cost=D("120"), category=self.category)
        self.product = Product.objects.create(owner=self.maria, name="Pot")
        self.item = RecipeItem.objects.create(product=self.product, material=self.material, quantity_used=D("1"), unit="kg")

    def core_urls(self):
        return [
            reverse("supplies:list"), reverse("supplies:add"), reverse("supplies:categories"),
            reverse("supplies:edit", args=[self.material.pk]), reverse("supplies:delete", args=[self.material.pk]),
            reverse("supplies:category_delete", args=[self.category.pk]),
            reverse("recipes:list"), reverse("recipes:add"), reverse("recipes:detail", args=[self.product.pk]),
            reverse("recipes:edit", args=[self.product.pk]), reverse("recipes:delete", args=[self.product.pk]),
            reverse("recipes:item_add", args=[self.product.pk]), reverse("recipes:item_edit", args=[self.item.pk]),
            reverse("recipes:item_delete", args=[self.item.pk]),
        ]

    def artisan_only_urls(self):
        return [url for url in self.core_urls() if url not in (
            reverse("supplies:list"), reverse("recipes:list"), reverse("recipes:detail", args=[self.product.pk]))]

    def counts(self):
        return (Material.objects.count(), Category.objects.count(), Product.objects.count(), RecipeItem.objects.count())


class AccessControlTests(SecurityTestBase):
    def test_every_core_url_requires_login(self):
        for url in self.core_urls():
            for method in (self.client.get, self.client.post):
                response = method(url)
                self.assertEqual(response.status_code, 302, url)
                self.assertIn("/login/", response["Location"], url)

    def test_admin_role_cannot_use_artisan_only_urls(self):
        self.client.force_login(self.admin)
        before = self.counts()
        for url in self.artisan_only_urls():
            for method in (self.client.get, self.client.post):
                response = method(url)
                self.assertEqual(response.status_code, 302, url)
                self.assertEqual(response["Location"], reverse("admin_dashboard"), url)
        self.assertEqual(self.counts(), before)

    def test_artisan_cannot_open_admin_dashboard(self):
        self.client.force_login(self.maria)
        self.assertRedirects(self.client.get(reverse("admin_dashboard")), reverse("artisan_dashboard"))

    def test_another_artisan_gets_404_on_every_record_url(self):
        self.client.force_login(self.juan)
        before = self.counts()
        for url in (reverse("supplies:edit", args=[self.material.pk]), reverse("supplies:delete", args=[self.material.pk]),
                    reverse("supplies:category_delete", args=[self.category.pk]), reverse("recipes:detail", args=[self.product.pk]),
                    reverse("recipes:edit", args=[self.product.pk]), reverse("recipes:delete", args=[self.product.pk]),
                    reverse("recipes:item_edit", args=[self.item.pk]), reverse("recipes:item_delete", args=[self.item.pk])):
            self.assertEqual(self.client.get(url).status_code, 404, url)
            if url != reverse("recipes:detail", args=[self.product.pk]):
                self.assertEqual(self.client.post(url).status_code, 404, url)
        self.assertEqual(self.client.post(reverse("recipes:item_add", args=[self.product.pk])).status_code, 404)
        self.assertEqual(self.counts(), before)

    def test_get_requests_never_change_data(self):
        self.client.force_login(self.maria)
        before = self.counts()
        for url in (reverse("supplies:delete", args=[self.material.pk]), reverse("supplies:category_delete", args=[self.category.pk]),
                    reverse("recipes:delete", args=[self.product.pk]), reverse("recipes:item_delete", args=[self.item.pk])):
            self.assertEqual(self.client.get(url).status_code, 200, url)
        self.assertEqual(self.counts(), before)

    def test_logout_needs_post(self):
        self.client.force_login(self.maria)
        self.client.get(reverse("logout"))
        self.assertEqual(self.client.get(reverse("profile")).status_code, 200)
        self.client.post(reverse("logout"))
        self.assertEqual(self.client.get(reverse("profile")).status_code, 302)


class ErrorPageTests(SecurityTestBase):
    def test_unknown_url_shows_custom_404_not_debug_page(self):
        for logged_in in (False, True):
            if logged_in:
                self.client.force_login(self.maria)
            response = self.client.get("/definitely/not/a/page/")
            self.assertEqual(response.status_code, 404)
            self.assertContains(response, "Page not found", status_code=404)
            self.assertNotContains(response, "Using the URLconf", status_code=404)
            self.assertNotContains(response, "Traceback", status_code=404)

    def test_huge_and_malformed_ids_return_404(self):
        self.client.force_login(self.maria)
        for url in ("/supplies/99999999999999999999999/edit/", "/recipes/99999999999999999999999/", "/recipes/0/",
                    "/recipes/items/99999999999999999999999/delete/", "/supplies/categories/0/delete/", "/recipes/abc/"):
            self.assertEqual(self.client.get(url).status_code, 404, url)

    @override_settings(ROOT_URLCONF="craftloom.tests")
    def test_server_error_shows_custom_500_page(self):
        client = Client(raise_request_exception=False)
        response = client.get("/boom/")
        self.assertEqual(response.status_code, 500)
        self.assertContains(response, "Something went wrong", status_code=500)
        self.assertNotContains(response, "simulated crash", status_code=500)
        self.assertNotContains(response, "Traceback", status_code=500)

    def test_csrf_failure_shows_custom_403_and_changes_nothing(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.maria)
        before = self.counts()
        response = client.post(reverse("recipes:delete", args=[self.product.pk]))
        self.assertEqual(response.status_code, 403)
        self.assertContains(response, "could not be verified", status_code=403)
        self.assertEqual(self.counts(), before)


class CodeSafetyTests(TestCase):
    def project_files(self, suffix):
        for file in Path(settings.BASE_DIR).rglob(f"*{suffix}"):
            parts = set(file.parts)
            if parts & {"venv", ".venv", "node_modules", "migrations", "staticfiles"} or file.name.startswith("tests"):
                continue
            yield file

    def test_templates_never_use_safe_filter_or_autoescape_off(self):
        for file in self.project_files(".html"):
            text = file.read_text(encoding="utf-8")
            self.assertNotIn("|safe", text, file)
            self.assertNotIn("autoescape off", text, file)

    def test_every_post_form_has_a_csrf_token(self):
        for file in self.project_files(".html"):
            text = file.read_text(encoding="utf-8").lower()
            if 'method="post"' in text:
                self.assertIn("csrf_token", text, file)

    def test_no_raw_sql_in_project_code(self):
        for file in self.project_files(".py"):
            text = file.read_text(encoding="utf-8")
            for banned in (".raw(", ".extra(", "cursor()", "RawSQL(", "mark_safe(", "csrf_exempt"):
                self.assertNotIn(banned, text, f"{file}: {banned}")

    def test_debug_and_secrets_come_from_the_environment(self):
        text = (Path(settings.BASE_DIR) / "craftloom" / "settings.py").read_text(encoding="utf-8")
        for needed in ('config("SECRET_KEY")', 'config("DEBUG"', 'config("DB_PASSWORD")'):
            self.assertIn(needed, text)
        self.assertFalse(settings.DEBUG)