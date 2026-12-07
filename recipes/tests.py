from decimal import Decimal as D

from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from supplies.models import Material

from .models import Product, RecipeItem


class RecipeTestBase(TestCase):
    def setUp(self):
        self.maria = User.objects.create_user("maria", "maria@example.com", "x")
        self.juan = User.objects.create_user("juan", "juan@example.com", "x")
        self.admin = User.objects.create_user("boss", "boss@example.com", "x", role=User.Role.ADMIN)
        self.clay = Material.objects.create(owner=self.maria, name="Clay", unit="kg", unit_cost=D("120"))
        self.cotton = Material.objects.create(owner=self.maria, name="Cotton", unit="yd", unit_cost=D("80"))
        self.beads = Material.objects.create(owner=self.maria, name="Beads", unit="pcs", unit_cost=D("0.50"))
        self.pot = Product.objects.create(owner=self.maria, name="Pot", yield_quantity=4, labor_cost=D("100"))
        self.juans_material = Material.objects.create(owner=self.juan, name="Glue", unit="ml", unit_cost=D("1"))
        self.juans_product = Product.objects.create(owner=self.juan, name="Card")
        self.client.force_login(self.maria)

    def add_item(self, material, quantity, unit=""):
        return self.client.post(reverse("recipes:item_add", args=[self.pot.pk]),
                                {"material": material.pk, "quantity_used": quantity, "unit": unit})


class CostTests(RecipeTestBase):
    def test_cost_and_price_are_exact(self):
        RecipeItem.objects.create(product=self.pot, material=self.clay, quantity_used=D("1.5"), unit="kg")
        RecipeItem.objects.create(product=self.pot, material=self.cotton, quantity_used=D("0.25"), unit="yd")
        RecipeItem.objects.create(product=self.pot, material=self.beads, quantity_used=D("40"), unit="pcs")
        self.assertEqual(self.pot.materials_cost, D("220"))
        self.assertEqual(self.pot.unit_cost, D("80.00"))
        self.assertEqual(self.pot.suggested_price, D("104.00"))
        self.assertEqual(self.pot.profit_per_unit, D("24.00"))

    def test_converted_units_give_the_same_cost(self):
        RecipeItem.objects.create(product=self.pot, material=self.clay, quantity_used=D("500"), unit="g")
        RecipeItem.objects.create(product=self.pot, material=self.cotton, quantity_used=D("45.72"), unit="cm")
        self.assertEqual(self.pot.materials_cost, D("100"))

    def test_unconvertible_unit_is_flagged_not_crashing(self):
        RecipeItem.objects.create(product=self.pot, material=self.beads, quantity_used=D("3"), unit="g")
        self.assertEqual(self.pot.materials_cost, D("0"))
        self.assertTrue(self.pot.has_unit_problems)
        response = self.client.get(reverse("recipes:detail", args=[self.pot.pk]))
        self.assertContains(response, "Can't convert g to pcs")


class RecipeItemTests(RecipeTestBase):
    def test_add_item_in_a_different_unit(self):
        response = self.add_item(self.clay, "250", "g")
        self.assertRedirects(response, reverse("recipes:detail", args=[self.pot.pk]))
        item = RecipeItem.objects.get(product=self.pot)
        self.assertEqual((item.quantity_used, item.unit), (D("250"), "g"))
        self.assertEqual(item.line_cost, D("30"))
        self.assertContains(self.client.get(reverse("recipes:detail", args=[self.pot.pk])), "= 0.25 kg")

    def test_add_item_defaults_to_material_unit(self):
        self.add_item(self.beads, "12")
        self.assertEqual(RecipeItem.objects.get(product=self.pot).unit, "pcs")

    def test_add_item_rejects_incompatible_units(self):
        self.assertContains(self.add_item(self.clay, "1", "ml"), "can&#x27;t be converted")
        self.assertContains(self.add_item(self.beads, "1", "g"), "can&#x27;t be converted")
        self.assertEqual(self.add_item(self.clay, "1", "furlong").status_code, 200)
        self.assertFalse(self.pot.items.exists())

    def test_add_item_rejects_bad_quantities(self):
        for quantity in ("0", "-2", "abc", ""):
            self.assertEqual(self.add_item(self.clay, quantity).status_code, 200, quantity)
        self.assertFalse(self.pot.items.exists())

    def test_cannot_add_another_users_material_or_a_duplicate(self):
        self.assertEqual(self.add_item(self.juans_material, "1").status_code, 200)
        self.add_item(self.clay, "1")
        self.assertEqual(self.add_item(self.clay, "2").status_code, 200)
        self.assertEqual(list(self.pot.items.values_list("material__name", flat=True)), ["Clay"])

    def test_add_item_only_accepts_post(self):
        self.assertEqual(self.client.get(reverse("recipes:item_add", args=[self.pot.pk])).status_code, 405)

    def test_edit_item_quantity_and_unit(self):
        item = RecipeItem.objects.create(product=self.pot, material=self.clay, quantity_used=D("1"), unit="kg")
        url = reverse("recipes:item_edit", args=[item.pk])
        self.assertRedirects(self.client.post(url, {"quantity_used": "750", "unit": "g"}),
                             reverse("recipes:detail", args=[self.pot.pk]))
        item.refresh_from_db()
        self.assertEqual((item.quantity_used, item.unit, item.line_cost), (D("750"), "g", D("90")))
        self.assertEqual(self.client.post(url, {"quantity_used": "1", "unit": "ml"}).status_code, 200)
        self.assertEqual(self.client.post(url, {"quantity_used": "0", "unit": "kg"}).status_code, 200)
        item.refresh_from_db()
        self.assertEqual(item.unit, "g")

    def test_remove_item_asks_for_confirmation(self):
        item = RecipeItem.objects.create(product=self.pot, material=self.clay, quantity_used=D("1"), unit="kg")
        url = reverse("recipes:item_delete", args=[item.pk])
        self.assertContains(self.client.get(url), "Yes, remove")
        self.assertTrue(RecipeItem.objects.filter(pk=item.pk).exists())
        self.assertRedirects(self.client.post(url), reverse("recipes:detail", args=[self.pot.pk]))
        self.assertFalse(RecipeItem.objects.filter(pk=item.pk).exists())
        self.assertTrue(Material.objects.filter(pk=self.clay.pk).exists())


class ProductTests(RecipeTestBase):
    def product_data(self, **over):
        data = {"name": "Vase", "description": "", "yield_quantity": "2", "labor_cost": "", "markup_percent": "30"}
        data.update(over)
        return data

    def test_create_product(self):
        response = self.client.post(reverse("recipes:add"), self.product_data(name="  Big   Vase "))
        product = Product.objects.get(owner=self.maria, name="Big Vase")
        self.assertRedirects(response, reverse("recipes:detail", args=[product.pk]))
        self.assertEqual(product.labor_cost, D("0"))

    def test_create_product_validation(self):
        for bad in ({"name": "POT"}, {"name": " "}, {"yield_quantity": "0"}, {"markup_percent": "1001"},
                    {"markup_percent": "-1"}, {"labor_cost": "-5"}):
            self.assertEqual(self.client.post(reverse("recipes:add"), self.product_data(**bad)).status_code, 200, bad)
        self.assertEqual(Product.objects.filter(owner=self.maria).count(), 1)

    def test_other_users_products_are_hidden(self):
        pk = self.juans_product.pk
        for name in ("recipes:detail", "recipes:edit", "recipes:delete"):
            self.assertEqual(self.client.get(reverse(name, args=[pk])).status_code, 404, name)
        self.assertEqual(self.client.post(reverse("recipes:delete", args=[pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("recipes:item_add", args=[pk]),
                                          {"material": self.clay.pk, "quantity_used": "1"}).status_code, 404)
        juans_item = RecipeItem.objects.create(product=self.juans_product, material=self.juans_material,
                                               quantity_used=D("1"), unit="ml")
        self.assertEqual(self.client.post(reverse("recipes:item_delete", args=[juans_item.pk])).status_code, 404)
        self.assertNotContains(self.client.get(reverse("recipes:list")), "Card")

    def test_admin_can_view_but_not_edit(self):
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(reverse("recipes:list")), "Card")
        response = self.client.get(reverse("recipes:detail", args=[self.pot.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.context["can_edit"])
        self.assertRedirects(self.client.get(reverse("recipes:add")), reverse("admin_dashboard"))

    def test_delete_product_asks_for_confirmation_and_keeps_materials(self):
        RecipeItem.objects.create(product=self.pot, material=self.clay, quantity_used=D("1"), unit="kg")
        url = reverse("recipes:delete", args=[self.pot.pk])
        self.assertContains(self.client.get(url), "Yes, delete")
        self.assertRedirects(self.client.post(url), reverse("recipes:list"))
        self.assertFalse(Product.objects.filter(pk=self.pot.pk).exists())
        self.assertTrue(Material.objects.filter(pk=self.clay.pk).exists())

    def test_deleting_a_user_with_recipes_works(self):
        RecipeItem.objects.create(product=self.pot, material=self.clay, quantity_used=D("1"), unit="kg")
        self.maria.delete()
        self.assertFalse(Product.objects.filter(owner_id=self.maria.pk).exists())
        self.assertFalse(Material.objects.filter(owner_id=self.maria.pk).exists())

    def test_database_rejects_invalid_values(self):
        for fields in ({"yield_quantity": 0}, {"markup_percent": D("1001")}, {"labor_cost": D("-1")}, {"name": "pot"}):
            with self.assertRaises(IntegrityError), transaction.atomic():
                Product.objects.create(**{"owner": self.maria, "name": "Other", **fields})
        with self.assertRaises(IntegrityError), transaction.atomic():
            RecipeItem.objects.create(product=self.pot, material=self.clay, quantity_used=D("0"), unit="kg")