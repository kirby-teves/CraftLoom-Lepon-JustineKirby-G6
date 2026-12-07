import django.db.models.deletion
import django.db.models.functions.text
from django.conf import settings
from django.db import migrations, models


def copy_material_unit(apps, schema_editor):
    RecipeItem = apps.get_model("recipes", "RecipeItem")
    items = list(RecipeItem.objects.select_related("material"))
    for item in items:
        item.unit = item.material.unit
    RecipeItem.objects.bulk_update(items, ["unit"], batch_size=500)


class Migration(migrations.Migration):

    dependencies = [
        ("recipes", "0001_initial"),
        ("supplies", "0002_hardening_constraints"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name="product",
            name="unique_product_per_owner",
        ),
        migrations.AddField(
            model_name="recipeitem",
            name="unit",
            field=models.CharField(default="", max_length=20),
            preserve_default=False,
        ),
        migrations.RunPython(copy_material_unit, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="recipeitem",
            name="material",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.RESTRICT,
                related_name="recipe_items",
                to="supplies.material",
            ),
        ),
        migrations.AddConstraint(
            model_name="product",
            constraint=models.UniqueConstraint(
                models.F("owner"),
                django.db.models.functions.text.Lower("name"),
                name="unique_product_per_owner_ci",
            ),
        ),
        migrations.AddConstraint(
            model_name="product",
            constraint=models.CheckConstraint(
                condition=models.Q(("name", ""), _negated=True),
                name="product_name_not_blank",
            ),
        ),
        migrations.AddConstraint(
            model_name="product",
            constraint=models.CheckConstraint(
                condition=models.Q(("yield_quantity__gte", 1)),
                name="product_yield_at_least_one",
            ),
        ),
        migrations.AddConstraint(
            model_name="product",
            constraint=models.CheckConstraint(
                condition=models.Q(("labor_cost__gte", 0)),
                name="product_labor_not_negative",
            ),
        ),
        migrations.AddConstraint(
            model_name="product",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    ("markup_percent__gte", 0), ("markup_percent__lte", 1000)
                ),
                name="product_markup_in_range",
            ),
        ),
        migrations.AddConstraint(
            model_name="recipeitem",
            constraint=models.CheckConstraint(
                condition=models.Q(("quantity_used__gt", 0)),
                name="recipe_quantity_positive",
            ),
        ),
        migrations.AddConstraint(
            model_name="recipeitem",
            constraint=models.CheckConstraint(
                condition=models.Q(("unit", ""), _negated=True),
                name="recipe_unit_not_blank",
            ),
        ),
    ]