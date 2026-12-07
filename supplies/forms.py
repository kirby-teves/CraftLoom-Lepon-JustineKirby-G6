from django import forms

from craftloom.utils import normalize_name

from .models import Category, Material
from .units import UNIT_SUGGESTIONS, can_convert, normalize_unit

__all__ = ["CategoryForm", "MaterialForm", "UNIT_SUGGESTIONS"]


class CategoryForm(forms.ModelForm):
    class Meta:
        model = Category
        fields = ("name",)

    def __init__(self, *args, owner=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.owner = owner

    def clean_name(self):
        name = normalize_name(self.cleaned_data["name"])
        if not name:
            raise forms.ValidationError("Category name is required.")
        if Category.objects.filter(owner=self.owner, name__iexact=name).exists():
            raise forms.ValidationError("You already have a category with this name.")
        return name


class MaterialForm(forms.ModelForm):
    class Meta:
        model = Material
        fields = ("name", "category", "unit", "quantity_in_stock", "unit_cost", "reorder_level")
        labels = {
            "quantity_in_stock": "Quantity in stock",
            "unit_cost": "Cost per unit (PHP)",
            "reorder_level": "Low-stock alert level",
        }
        help_texts = {
            "unit": "g, kg, ml, l, cm, m and yd can be converted in recipes. Other units (pcs, sheet, ...) can't.",
        }
        widgets = {
            "unit": forms.TextInput(attrs={"list": "unit-options", "placeholder": "e.g. g, pcs, yd"}),
            "quantity_in_stock": forms.NumberInput(attrs={"step": "0.001", "min": "0"}),
            "unit_cost": forms.NumberInput(attrs={"step": "0.01", "min": "0"}),
            "reorder_level": forms.NumberInput(attrs={"step": "0.001", "min": "0"}),
        }

    def __init__(self, *args, owner, **kwargs):
        super().__init__(*args, **kwargs)
        self.owner = owner
        self.fields["category"].queryset = Category.objects.filter(owner=owner)
        self.fields["category"].required = False
        self.fields["category"].empty_label = "Uncategorized"

    def clean_name(self):
        name = normalize_name(self.cleaned_data["name"])
        if not name:
            raise forms.ValidationError("Material name is required.")
        duplicates = Material.objects.filter(owner=self.owner, name__iexact=name)
        if self.instance.pk:
            duplicates = duplicates.exclude(pk=self.instance.pk)
        if duplicates.exists():
            raise forms.ValidationError("You already have a material with this name.")
        return name

    def clean_unit(self):
        unit = normalize_unit(self.cleaned_data["unit"])
        if not unit:
            raise forms.ValidationError("Unit is required.")
        if self.instance.pk:
            used_units = set(self.instance.recipe_items.values_list("unit", flat=True))
            blocked = sorted(u for u in used_units if not can_convert(u, unit))
            if blocked:
                raise forms.ValidationError(
                    f"This material is used in recipes measured in {', '.join(blocked)}, "
                    f"which can't be converted to {unit}. Choose a compatible unit."
                )
        return unit

    def clean_unit_cost(self):
        cost = self.cleaned_data["unit_cost"]
        if cost <= 0:
            raise forms.ValidationError("Cost per unit must be greater than zero.")
        return cost