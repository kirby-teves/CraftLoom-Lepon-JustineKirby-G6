import io

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import UserCreationForm
from PIL import Image, ImageOps

from craftloom.utils import normalize_name

User = get_user_model()
MAX_PHOTO_MB = 2
MAX_PHOTO_PIXELS = 25_000_000
PHOTO_SIZE = (512, 512)


def process_photo(upload):
    upload.seek(0)
    image = Image.open(upload)
    image = ImageOps.exif_transpose(image).convert("RGB")
    image.thumbnail(PHOTO_SIZE)
    buffer = io.BytesIO()
    image.save(buffer, "JPEG", quality=85, optimize=True)
    return buffer.getvalue()


class RegistrationForm(UserCreationForm):
    first_name = forms.CharField(max_length=150, required=True)
    last_name = forms.CharField(max_length=150, required=True)
    email = forms.EmailField(required=True)
    business_name = forms.CharField(max_length=120, required=False, label="Business / shop name (optional)")

    class Meta:
        model = User
        fields = ("username", "first_name", "last_name", "email", "business_name")

    def clean_username(self):
        username = self.cleaned_data["username"]
        if User.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError("This username is already taken.")
        return username

    def clean_first_name(self):
        return normalize_name(self.cleaned_data["first_name"])

    def clean_last_name(self):
        return normalize_name(self.cleaned_data["last_name"])

    def clean_business_name(self):
        return normalize_name(self.cleaned_data.get("business_name", ""))

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("An account with this email already exists.")
        return email

    def save(self, commit=True):
        user = super().save(commit=False)
        user.role = User.Role.ARTISAN
        if commit:
            user.save()
        return user


class ProfileForm(forms.ModelForm):
    photo = forms.ImageField(required=False, label="Profile photo")
    remove_photo = forms.BooleanField(required=False, label="Remove my current photo")

    class Meta:
        model = User
        fields = ("first_name", "last_name", "email", "contact_number", "business_name")

    def clean_first_name(self):
        name = normalize_name(self.cleaned_data["first_name"])
        if not name:
            raise forms.ValidationError("First name is required.")
        return name

    def clean_last_name(self):
        name = normalize_name(self.cleaned_data["last_name"])
        if not name:
            raise forms.ValidationError("Last name is required.")
        return name

    def clean_business_name(self):
        return normalize_name(self.cleaned_data.get("business_name", ""))

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("Another account already uses this email.")
        return email

    def clean_photo(self):
        photo = self.cleaned_data.get("photo")
        if not photo:
            return photo
        if photo.size > MAX_PHOTO_MB * 1024 * 1024:
            raise forms.ValidationError(f"Photo must be {MAX_PHOTO_MB} MB or smaller.")
        width, height = photo.image.size
        if width * height > MAX_PHOTO_PIXELS:
            raise forms.ValidationError("That image is too large. Please choose a smaller one.")
        return photo

    def save(self, commit=True):
        user = super().save(commit=False)
        if self.cleaned_data.get("remove_photo"):
            user.photo_data = None
        photo = self.cleaned_data.get("photo")
        if photo:
            user.photo_data = process_photo(photo)
        if commit:
            user.save()
        return user