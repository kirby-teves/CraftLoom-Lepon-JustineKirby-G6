from decimal import Decimal

from django import forms

from craftloom.utils import normalize_name
from supplies.models import Material
from supplies.units import CONVERTIBLE_UNITS, can_convert, compatible_units, normalize_unit

from .models import Product, RecipeItem

SAME_AS_MATERIAL = ""


class ProductForm(forms.ModelForm):
    class Meta:
        model = Product
        fields = ("name", "description", "yield_quantity", "labor_cost", "markup_percent")
        labels = {
            "yield_quantity": "Pieces made per batch",
            "labor_cost": "Labor cost per batch (PHP)",
            "markup_percent": "Profit markup (%)",
        }
        widgets = {
            "description": forms.Textarea(attrs={"rows": 3}),
            "yield_quantity": forms.NumberInput(attrs={"min": "1", "step": "1"}),
            "labor_cost": forms.NumberInput(attrs={"min": "0", "step": "0.01", "placeholder": "0"}),
            "markup_percent": forms.NumberInput(attrs={"min": "0", "max": "1000", "step": "0.01"}),
        }

    def __init__(self, *args, owner, **kwargs):
        super().__init__(*args, **kwargs)
        self.owner = owner
        self.fields["description"].required = False
        self.fields["labor_cost"].required = False
        if not self.instance.pk:
            self.fields["labor_cost"].initial = None

    def clean_name(self):
        name = normalize_name(self.cleaned_data["name"])
        if not name:
            raise forms.ValidationError("Product name is required.")
        duplicates = Product.objects.filter(owner=self.owner, name__iexact=name)
        if self.instance.pk:
            duplicates = duplicates.exclude(pk=self.instance.pk)
        if duplicates.exists():
            raise forms.ValidationError("You already have a product with this name.")
        return name

    def clean_description(self):
        return self.cleaned_data.get("description", "").strip()

    def clean_labor_cost(self):
        value = self.cleaned_data.get("labor_cost")
        return Decimal("0") if value is None else value


def clean_positive_quantity(quantity):
    if quantity is None or quantity <= 0:
        raise forms.ValidationError("Quantity must be greater than zero.")
    return quantity


class RecipeItemForm(forms.ModelForm):
    unit = forms.ChoiceField(
        required=False,
        label="Unit used in the recipe",
        help_text="You can use a different unit than the material, e.g. g for a material bought in kg.",
    )

    class Meta:
        model = RecipeItem
        fields = ("material", "quantity_used", "unit")
        labels = {"quantity_used": "Quantity used per batch"}
        widgets = {"quantity_used": forms.NumberInput(attrs={"min": "0.001", "step": "0.001", "placeholder": "e.g. 0.5"})}

    def __init__(self, *args, product, **kwargs):
        super().__init__(*args, **kwargs)
        self.product = product
        used = product.items.values_list("material_id", flat=True)
        self.fields["material"].queryset = Material.objects.filter(owner=product.owner).exclude(pk__in=used)
        self.fields["material"].empty_label = "Choose a material"
        self.fields["unit"].choices = [(SAME_AS_MATERIAL, "Same as the material")] + [(u, u) for u in CONVERTIBLE_UNITS]

    def clean_quantity_used(self):
        return clean_positive_quantity(self.cleaned_data.get("quantity_used"))

    def clean(self):
        cleaned = super().clean()
        material = cleaned.get("material")
        if material is None:
            return cleaned
        unit = normalize_unit(cleaned.get("unit")) or material.unit
        if not can_convert(unit, material.unit):
            self.add_error(
                "unit",
                f'"{material.name}" is measured in {material.unit}, which can\'t be converted to {unit}.',
            )
        else:
            cleaned["unit"] = unit
            self.instance.unit = unit
        return cleaned


class RecipeItemEditForm(forms.ModelForm):
    unit = forms.ChoiceField(label="Unit used in the recipe")

    class Meta:
        model = RecipeItem
        fields = ("quantity_used", "unit")
        labels = {"quantity_used": "Quantity used per batch"}
        widgets = {"quantity_used": forms.NumberInput(attrs={"min": "0.001", "step": "0.001"})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        units = compatible_units(self.instance.material.unit)
        if self.instance.material.unit not in units:
            units.insert(0, self.instance.material.unit)
        self.fields["unit"].choices = [(u, u) for u in units]
        if self.instance.unit not in units:
            self.initial["unit"] = self.instance.material.unit

    def clean_quantity_used(self):
        return clean_positive_quantity(self.cleaned_data.get("quantity_used"))