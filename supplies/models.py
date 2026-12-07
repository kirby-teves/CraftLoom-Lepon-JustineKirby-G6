from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower

ZERO = Decimal("0")


class Category(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="material_categories")
    name = models.CharField(max_length=60)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "categories"
        constraints = [
            models.UniqueConstraint("owner", Lower("name"), name="unique_category_per_owner_ci"),
            models.CheckConstraint(condition=~Q(name=""), name="category_name_not_blank"),
        ]

    def __str__(self):
        return self.name


class Material(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="materials")
    category = models.ForeignKey(Category, on_delete=models.SET_NULL, null=True, blank=True, related_name="materials")
    name = models.CharField(max_length=100)
    unit = models.CharField(max_length=20)
    quantity_in_stock = models.DecimalField(max_digits=12, decimal_places=3, default=ZERO, validators=[MinValueValidator(ZERO)])
    unit_cost = models.DecimalField(max_digits=12, decimal_places=2, validators=[MinValueValidator(ZERO)])
    reorder_level = models.DecimalField(max_digits=12, decimal_places=3, default=ZERO, validators=[MinValueValidator(ZERO)])
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint("owner", Lower("name"), name="unique_material_per_owner_ci"),
            models.CheckConstraint(condition=~Q(name=""), name="material_name_not_blank"),
            models.CheckConstraint(condition=~Q(unit=""), name="material_unit_not_blank"),
            models.CheckConstraint(condition=Q(quantity_in_stock__gte=0), name="material_stock_not_negative"),
            models.CheckConstraint(condition=Q(unit_cost__gte=0), name="material_cost_not_negative"),
            models.CheckConstraint(condition=Q(reorder_level__gte=0), name="material_reorder_not_negative"),
        ]

    def __str__(self):
        return f"{self.name} ({self.unit})"

    @property
    def is_low_stock(self):
        return self.reorder_level > 0 and self.quantity_in_stock <= self.reorder_level

    @property
    def stock_value(self):
        return self.quantity_in_stock * self.unit_cost