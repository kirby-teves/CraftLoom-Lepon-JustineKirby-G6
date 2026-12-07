from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView
from django.db import IntegrityError, transaction
from django.http import Http404, HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_GET, require_http_methods

from .decorators import role_required
from .forms import ProfileForm, RegistrationForm
from .models import User


def home(request):
    return redirect("dashboard" if request.user.is_authenticated else "login")


@require_http_methods(["GET", "POST"])
def register(request):
    if request.user.is_authenticated:
        return redirect("dashboard")
    form = RegistrationForm(request.POST or None)
    if request.method == "POST":
        if form.is_valid():
            try:
                with transaction.atomic():
                    user = form.save()
            except IntegrityError:
                form.add_error(None, "That username or email is already registered.")
            else:
                login(request, user, backend="accounts.backends.EmailOrUsernameBackend")
                messages.success(request, f"Welcome to CraftLoom, {user.first_name}! Your account was created.")
                return redirect("dashboard")
        messages.error(request, "Registration failed. Please fix the errors below.")
    return render(request, "accounts/register.html", {"form": form})


class CraftLoomLoginView(LoginView):
    template_name = "accounts/login.html"
    redirect_authenticated_user = True

    def form_valid(self, form):
        messages.success(self.request, f"Welcome back, {form.get_user().display_name}!")
        return super().form_valid(form)

    def form_invalid(self, form):
        messages.error(self.request, "Invalid username/email or password.")
        return super().form_invalid(form)


def logout_view(request):
    if request.method != "POST":
        return redirect("home")
    logout(request)
    messages.success(request, "You have been logged out.")
    return redirect("login")


@login_required
@require_GET
def dashboard(request):
    return redirect("admin_dashboard" if request.user.is_admin_role else "artisan_dashboard")


@role_required(User.Role.ARTISAN)
@require_GET
def artisan_dashboard(request):
    modules = [
        ("Supply Manager", "Track raw materials, categories and units.", "supplies:list"),
        ("Recipe & Pricing Creator", "Build product recipes and see exact unit costs.", "recipes:list"),
        ("Production Logger", "Log batches and auto-deduct stock.", None),
    ]
    return render(request, "accounts/dashboard_artisan.html", {"modules": modules})


@role_required(User.Role.ADMIN)
@require_GET
def admin_dashboard(request):
    context = {
        "total_users": User.objects.count(),
        "artisan_count": User.objects.filter(role=User.Role.ARTISAN).count(),
        "admin_count": User.objects.filter(role=User.Role.ADMIN).count(),
        "users": User.objects.order_by("-date_joined")[:25],
    }
    return render(request, "accounts/dashboard_admin.html", context)


@login_required
@require_GET
def profile(request):
    return render(request, "accounts/profile.html", {"profile_user": request.user})


@login_required
@require_http_methods(["GET", "POST"])
def profile_edit(request):
    form = ProfileForm(request.POST or None, request.FILES or None, instance=request.user)
    if request.method == "POST":
        if form.is_valid():
            try:
                with transaction.atomic():
                    form.save()
            except IntegrityError:
                form.add_error("email", "Another account already uses this email.")
            else:
                messages.success(request, "Your profile was updated.")
                return redirect("profile")
        messages.error(request, "Could not update profile. Please fix the errors below.")
    return render(request, "accounts/profile_edit.html", {"form": form})


@login_required
@require_GET
def profile_photo(request):
    if not request.user.has_photo:
        raise Http404("No photo")
    response = HttpResponse(bytes(request.user.photo_data), content_type="image/jpeg")
    response["Cache-Control"] = "private, no-store"
    return response