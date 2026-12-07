from decimal import ROUND_HALF_UP, Decimal

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower

from supplies.units import can_convert, convert

ZERO = Decimal("0")
CENT = Decimal("0.01")


def money(value):
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


class Product(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="products")
    name = models.CharField(max_length=100)
    description = models.TextField(blank=True)
    yield_quantity = models.PositiveIntegerField(default=1, validators=[MinValueValidator(1)])
    labor_cost = models.DecimalField(max_digits=10, decimal_places=2, default=ZERO, validators=[MinValueValidator(ZERO)])
    markup_percent = models.DecimalField(
        max_digits=6, decimal_places=2, default=Decimal("30"),
        validators=[MinValueValidator(ZERO), MaxValueValidator(Decimal("1000"))],
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint("owner", Lower("name"), name="unique_product_per_owner_ci"),
            models.CheckConstraint(condition=~Q(name=""), name="product_name_not_blank"),
            models.CheckConstraint(condition=Q(yield_quantity__gte=1), name="product_yield_at_least_one"),
            models.CheckConstraint(condition=Q(labor_cost__gte=0), name="product_labor_not_negative"),
            models.CheckConstraint(condition=Q(markup_percent__gte=0, markup_percent__lte=1000), name="product_markup_in_range"),
        ]

    def __str__(self):
        return self.name

    @property
    def materials_cost(self):
        return sum((item.line_cost for item in self.items.all()), ZERO)

    @property
    def batch_cost(self):
        return self.materials_cost + self.labor_cost

    @property
    def unit_cost(self):
        return money(self.batch_cost / self.yield_quantity)

    @property
    def suggested_price(self):
        return money(self.unit_cost * (Decimal("1") + self.markup_percent / Decimal("100")))

    @property
    def profit_per_unit(self):
        return self.suggested_price - self.unit_cost

    @property
    def has_unit_problems(self):
        return any(item.unit_mismatch for item in self.items.all())


class RecipeItem(models.Model):
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="items")
    material = models.ForeignKey("supplies.Material", on_delete=models.RESTRICT, related_name="recipe_items")
    quantity_used = models.DecimalField(max_digits=12, decimal_places=3, validators=[MinValueValidator(Decimal("0.001"))])
    unit = models.CharField(max_length=20)

    class Meta:
        ordering = ["material__name"]
        constraints = [
            models.UniqueConstraint(fields=["product", "material"], name="unique_material_per_product"),
            models.CheckConstraint(condition=Q(quantity_used__gt=0), name="recipe_quantity_positive"),
            models.CheckConstraint(condition=~Q(unit=""), name="recipe_unit_not_blank"),
        ]

    def __str__(self):
        return f"{self.quantity_used} {self.unit} of {self.material.name}"

    @property
    def unit_mismatch(self):
        return not can_convert(self.unit, self.material.unit)

    @property
    def is_converted(self):
        return not self.unit_mismatch and self.unit != self.material.unit

    @property
    def quantity_in_material_unit(self):
        if self.unit_mismatch:
            return None
        return convert(self.quantity_used, self.unit, self.material.unit)

    @property
    def converted_display(self):
        quantity = self.quantity_in_material_unit
        if quantity is None:
            return ""
        return format(quantity.quantize(Decimal("0.0001")).normalize(), "f")

    @property
    def line_cost(self):
        quantity = self.quantity_in_material_unit
        if quantity is None:
            return ZERO
        return quantity * self.material.unit_cost