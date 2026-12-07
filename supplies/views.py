from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.db.models import Count, Q, RestrictedError
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_http_methods

from accounts.decorators import role_required
from accounts.models import User
from craftloom.utils import parse_id

from .forms import UNIT_SUGGESTIONS, CategoryForm, MaterialForm
from .models import Category, Material

DUPLICATE_MESSAGE = "That name is already in use. Please choose another one."


def visible_materials(user):
    materials = Material.objects.select_related("category", "owner")
    if user.is_admin_role:
        return materials
    return materials.filter(owner=user)


@login_required
@require_GET
def material_list(request):
    materials = visible_materials(request.user)
    query = request.GET.get("q", "").strip()[:100]
    category_id = parse_id(request.GET.get("category", ""))
    if query:
        materials = materials.filter(Q(name__icontains=query) | Q(category__name__icontains=query))
    if category_id is not None:
        materials = materials.filter(category_id=category_id)
    materials = list(materials)
    if request.user.is_admin_role:
        categories = Category.objects.all()
    else:
        categories = Category.objects.filter(owner=request.user)
    context = {
        "materials": materials,
        "categories": categories,
        "query": query,
        "selected_category": str(category_id) if category_id is not None else "",
        "low_count": sum(1 for m in materials if m.is_low_stock),
        "total_value": sum(m.stock_value for m in materials),
    }
    return render(request, "supplies/list.html", context)


def save_material(request, form, success_message):
    try:
        with transaction.atomic():
            material = form.save(commit=False)
            material.owner = request.user
            material.save()
    except IntegrityError:
        form.add_error("name", DUPLICATE_MESSAGE)
        return None
    messages.success(request, success_message.format(name=material.name))
    return material


@role_required(User.Role.ARTISAN)
@require_http_methods(["GET", "POST"])
def material_create(request):
    form = MaterialForm(request.POST or None, owner=request.user)
    if request.method == "POST":
        if form.is_valid() and save_material(request, form, '"{name}" was added to your supplies.'):
            return redirect("supplies:list")
        messages.error(request, "Could not save the material. Please fix the errors below.")
    return render(request, "supplies/form.html", {"form": form, "title": "Add material", "units": UNIT_SUGGESTIONS})


@role_required(User.Role.ARTISAN)
@require_http_methods(["GET", "POST"])
def material_update(request, pk):
    material = get_object_or_404(Material, pk=pk, owner=request.user)
    title = f"Edit {material.name}"
    form = MaterialForm(request.POST or None, instance=material, owner=request.user)
    if request.method == "POST":
        if form.is_valid() and save_material(request, form, '"{name}" was updated.'):
            return redirect("supplies:list")
        messages.error(request, "Could not update the material. Please fix the errors below.")
    return render(request, "supplies/form.html", {"form": form, "title": title, "units": UNIT_SUGGESTIONS})


@role_required(User.Role.ARTISAN)
@require_http_methods(["GET", "POST"])
def material_delete(request, pk):
    material = get_object_or_404(Material, pk=pk, owner=request.user)
    used_in = list(material.recipe_items.select_related("product").order_by("product__name"))
    if request.method == "POST" and not used_in:
        name = material.name
        try:
            with transaction.atomic():
                material.delete()
        except RestrictedError:
            messages.error(request, f'"{name}" is used in a recipe. Remove it from that recipe first.')
            return redirect("supplies:list")
        messages.success(request, f'"{name}" was deleted.')
        return redirect("supplies:list")
    if request.method == "POST":
        messages.error(request, f'"{material.name}" is used in a recipe. Remove it from that recipe first.')
    return render(request, "supplies/confirm_delete.html", {"material": material, "used_in": used_in})


@role_required(User.Role.ARTISAN)
@require_http_methods(["GET", "POST"])
def category_list(request):
    form = CategoryForm(request.POST or None, owner=request.user)
    if request.method == "POST":
        if form.is_valid():
            try:
                with transaction.atomic():
                    category = form.save(commit=False)
                    category.owner = request.user
                    category.save()
            except IntegrityError:
                form.add_error("name", DUPLICATE_MESSAGE)
            else:
                messages.success(request, f'Category "{category.name}" was added.')
                return redirect("supplies:categories")
        messages.error(request, "Could not add the category. Please fix the errors below.")
    categories = Category.objects.filter(owner=request.user).annotate(material_count=Count("materials"))
    return render(request, "supplies/categories.html", {"form": form, "categories": categories})


@role_required(User.Role.ARTISAN)
@require_http_methods(["GET", "POST"])
def category_delete(request, pk):
    category = get_object_or_404(
        Category.objects.annotate(material_count=Count("materials")), pk=pk, owner=request.user
    )
    if request.method == "POST":
        name = category.name
        with transaction.atomic():
            category.delete()
        messages.success(request, f'Category "{name}" was deleted. Its materials are now uncategorized.')
        return redirect("supplies:categories")
    return render(request, "supplies/category_confirm_delete.html", {"category": category})