from decimal import Decimal as D

from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from recipes.models import Product, RecipeItem

from .models import Category, Material
from .units import can_convert, compatible_units, convert, normalize_unit


class UnitConversionTests(TestCase):
    def test_converts_within_each_group_exactly(self):
        self.assertEqual(convert(D("250"), "g", "kg"), D("0.25"))
        self.assertEqual(convert(D("1.5"), "kg", "g"), D("1500"))
        self.assertEqual(convert(D("1.5"), "l", "ml"), D("1500"))
        self.assertEqual(convert(D("1"), "yd", "cm"), D("91.44"))
        self.assertEqual(convert(D("45.72"), "cm", "yd"), D("0.5"))
        self.assertEqual(convert(D("2"), "m", "cm"), D("200"))
        self.assertEqual(convert(D("7"), "pcs", "pcs"), D("7"))

    def test_cannot_convert_between_groups(self):
        self.assertFalse(can_convert("g", "ml"))
        self.assertFalse(can_convert("pcs", "g"))
        self.assertTrue(can_convert("pcs", "pcs"))
        with self.assertRaises(ValueError):
            convert(D("1"), "kg", "l")

    def test_unit_names_are_normalized(self):
        self.assertEqual(normalize_unit(" Grams "), "g")
        self.assertEqual(normalize_unit("YARDS"), "yd")
        self.assertEqual(normalize_unit("Sheet"), "sheet")
        self.assertTrue(can_convert("Kilograms", "g"))

    def test_compatible_units(self):
        self.assertEqual(compatible_units("kg"), ["g", "kg"])
        self.assertEqual(compatible_units("yd"), ["cm", "m", "yd"])
        self.assertEqual(compatible_units("pcs"), ["pcs"])


class SupplyTestBase(TestCase):
    def setUp(self):
        self.maria = User.objects.create_user("maria", "maria@example.com", "x")
        self.juan = User.objects.create_user("juan", "juan@example.com", "x")
        self.admin = User.objects.create_user("boss", "boss@example.com", "x", role=User.Role.ADMIN)
        self.fabric = Category.objects.create(owner=self.maria, name="Fabric")
        self.clay = Material.objects.create(owner=self.maria, name="Clay", unit="kg", quantity_in_stock=D("10"),
                                            unit_cost=D("120"), category=self.fabric)
        self.juans = Material.objects.create(owner=self.juan, name="Juan's glue", unit="ml", unit_cost=D("1"))
        self.client.force_login(self.maria)

    def material_data(self, **over):
        data = {"name": "Cotton", "unit": "yd", "quantity_in_stock": "5", "unit_cost": "80", "reorder_level": "1", "category": ""}
        data.update(over)
        return data


class MaterialTests(SupplyTestBase):
    def test_list_requires_login(self):
        self.client.logout()
        response = self.client.get(reverse("supplies:list"))
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login/", response["Location"])

    def test_artisan_sees_only_own_materials(self):
        response = self.client.get(reverse("supplies:list"))
        self.assertContains(response, "Clay")
        self.assertNotContains(response, "Juan&#x27;s glue")

    def test_admin_sees_all_but_cannot_add(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse("supplies:list"))
        self.assertContains(response, "Clay")
        self.assertContains(response, "Juan&#x27;s glue")
        self.assertRedirects(self.client.get(reverse("supplies:add")), reverse("admin_dashboard"))

    def test_create_material_normalizes_name_and_unit(self):
        response = self.client.post(reverse("supplies:add"), self.material_data(name="  Cotton   cloth ", unit="Yards"))
        self.assertRedirects(response, reverse("supplies:list"))
        material = Material.objects.get(owner=self.maria, name="Cotton cloth")
        self.assertEqual(material.unit, "yd")

    def test_create_material_validation(self):
        for bad in ({"quantity_in_stock": "-1"}, {"unit_cost": "0"}, {"name": "   "}, {"name": "CLAY"},
                    {"unit": ""}, {"reorder_level": "-5"}, {"unit_cost": "abc"}):
            response = self.client.post(reverse("supplies:add"), self.material_data(**bad))
            self.assertEqual(response.status_code, 200, bad)
        self.assertEqual(Material.objects.filter(owner=self.maria).count(), 1)

    def test_cannot_use_another_users_category(self):
        juans_category = Category.objects.create(owner=self.juan, name="Juan stuff")
        response = self.client.post(reverse("supplies:add"), self.material_data(category=juans_category.pk))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Material.objects.filter(name="Cotton").exists())

    def test_cannot_edit_or_delete_another_users_material(self):
        for name in ("supplies:edit", "supplies:delete"):
            self.assertEqual(self.client.get(reverse(name, args=[self.juans.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("supplies:delete", args=[self.juans.pk])).status_code, 404)
        self.assertTrue(Material.objects.filter(pk=self.juans.pk).exists())

    def test_delete_asks_for_confirmation(self):
        url = reverse("supplies:delete", args=[self.clay.pk])
        response = self.client.get(url)
        self.assertContains(response, "Yes, delete")
        self.assertTrue(Material.objects.filter(pk=self.clay.pk).exists())
        self.assertRedirects(self.client.post(url), reverse("supplies:list"))
        self.assertFalse(Material.objects.filter(pk=self.clay.pk).exists())

    def test_material_used_in_recipe_cannot_be_deleted(self):
        product = Product.objects.create(owner=self.maria, name="Pot")
        RecipeItem.objects.create(product=product, material=self.clay, quantity_used=D("1"), unit="kg")
        url = reverse("supplies:delete", args=[self.clay.pk])
        response = self.client.get(url)
        self.assertContains(response, "can't be deleted")
        self.assertContains(response, "Pot")
        self.client.post(url)
        self.assertTrue(Material.objects.filter(pk=self.clay.pk).exists())

    def test_unit_change_must_stay_compatible_with_recipes(self):
        product = Product.objects.create(owner=self.maria, name="Pot")
        RecipeItem.objects.create(product=product, material=self.clay, quantity_used=D("500"), unit="g")
        url = reverse("supplies:edit", args=[self.clay.pk])
        data = self.material_data(name="Clay", unit="pcs", unit_cost="120")
        self.assertContains(self.client.post(url, data), "can&#x27;t be converted")
        self.clay.refresh_from_db()
        self.assertEqual(self.clay.unit, "kg")
        self.assertRedirects(self.client.post(url, {**data, "unit": "g", "unit_cost": "0.12"}), reverse("supplies:list"))
        self.clay.refresh_from_db()
        self.assertEqual(self.clay.unit, "g")

    def test_bad_filter_values_do_not_crash(self):
        for params in ({"category": "abc"}, {"category": "99999999999999999999"}, {"category": "１"}, {"q": "x" * 5000}):
            self.assertEqual(self.client.get(reverse("supplies:list"), params).status_code, 200, params)

    def test_list_only_accepts_get(self):
        self.assertEqual(self.client.post(reverse("supplies:list")).status_code, 405)


class CategoryTests(SupplyTestBase):
    def test_create_category_and_reject_duplicates(self):
        url = reverse("supplies:categories")
        self.assertRedirects(self.client.post(url, {"name": "  Beads "}), url)
        self.assertTrue(Category.objects.filter(owner=self.maria, name="Beads").exists())
        self.assertContains(self.client.post(url, {"name": "FABRIC"}), "already have a category")
        self.assertEqual(self.client.post(url, {"name": "   "}).status_code, 200)
        self.assertEqual(Category.objects.filter(owner=self.maria).count(), 2)

    def test_category_delete_asks_for_confirmation(self):
        url = reverse("supplies:category_delete", args=[self.fabric.pk])
        response = self.client.get(url)
        self.assertContains(response, "Yes, delete")
        self.assertContains(response, "1 material in this category")
        self.assertTrue(Category.objects.filter(pk=self.fabric.pk).exists())
        self.assertRedirects(self.client.post(url), reverse("supplies:categories"))
        self.assertFalse(Category.objects.filter(pk=self.fabric.pk).exists())
        self.clay.refresh_from_db()
        self.assertIsNone(self.clay.category)

    def test_cannot_delete_another_users_category(self):
        juans_category = Category.objects.create(owner=self.juan, name="Juan stuff")
        self.assertEqual(self.client.post(reverse("supplies:category_delete", args=[juans_category.pk])).status_code, 404)


class SupplyConstraintTests(SupplyTestBase):
    def assert_rejected(self, **fields):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Material.objects.create(**{"owner": self.maria, "name": "Thing", "unit": "g", "unit_cost": D("1"), **fields})

    def test_database_rejects_invalid_materials(self):
        self.assert_rejected(quantity_in_stock=D("-1"))
        self.assert_rejected(unit_cost=D("-1"))
        self.assert_rejected(reorder_level=D("-1"))
        self.assert_rejected(unit="")
        self.assert_rejected(name="")
        self.assert_rejected(name="CLAY")

    def test_database_rejects_case_insensitive_duplicate_category(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Category.objects.create(owner=self.maria, name="fabric")
        Category.objects.create(owner=self.juan, name="fabric")