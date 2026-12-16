import uuid

from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.core.validators import RegexValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone

phone_validator = RegexValidator(r"^998\d{9}$", "Telefon 998XXXXXXXXX ko'rinishida bo'lishi kerak.")
pinfl_validator = RegexValidator(r"^\d{14}$", "JShShIR 14 ta raqam.")


class Kind(models.TextChoices):
    """Foydalanuvchi turi. Xodimning nima qila olishi — `role` (dinamik, `staff.Role`)."""

    CANDIDATE = "candidate", "Talaba"
    STAFF = "staff", "Xodim"


class UserManager(BaseUserManager):
    use_in_migrations = True

    def create_user(self, phone, password=None, **extra):
        if not phone:
            raise ValueError("Telefon kerak")
        user = self.model(phone=phone, **extra)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, phone, password=None, **extra):
        extra.update(kind=Kind.STAFF, is_superuser=True)
        return self.create_user(phone, password, **extra)


class User(AbstractBaseUser, PermissionsMixin):
    """Talaba telefon + parol bilan kiradi. Xodim admin panelga (`/api/admin/v1`) email kodi yoki
    telefon/email + parol bilan; texnik `/admin/` ga — telefon + parol.

    Talabaning ismi IIV dan olinadi (CitizenProfile); xodimniki qo'lda yoziladi.
    Xodimning ruxsatlari — `role` (staff.Role); super admin — `role.locked` yoki `is_superuser`.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    phone = models.CharField("telefon", max_length=12, unique=True, validators=[phone_validator])
    email = models.EmailField("email", blank=True)
    full_name = models.CharField("F.I.Sh.", max_length=255, blank=True)
    kind = models.CharField("turi", max_length=16, choices=Kind.choices, default=Kind.CANDIDATE)
    role = models.ForeignKey(
        "staff.Role", verbose_name="rol", on_delete=models.PROTECT, null=True, blank=True, related_name="users",
        help_text="Faqat xodimda: admin panelda nimani ko'ra va qila olishi.",
    )
    is_active = models.BooleanField("faol", default=True)
    blocked_at = models.DateTimeField("bloklangan", null=True, blank=True)
    blocked_reason = models.CharField("bloklash sababi", max_length=255, blank=True)
    is_staff = models.BooleanField("admin panelga kiradi", default=False, editable=False)
    date_joined = models.DateTimeField("ro'yxatdan o'tgan", default=timezone.now)

    objects = UserManager()

    USERNAME_FIELD = "phone"
    REQUIRED_FIELDS = []

    class Meta:
        verbose_name = "foydalanuvchi"
        verbose_name_plural = "foydalanuvchilar"
        ordering = ["-date_joined"]
        constraints = [
            # Xodim email bilan kiradi — email xodimlar orasida takrorlanmasin
            models.UniqueConstraint(fields=["email"], condition=Q(kind="staff") & ~Q(email=""),
                                    name="unique_staff_email"),
        ]

    def save(self, *args, **kwargs):
        # Texnik /admin/ ga kirish faqat turdan kelib chiqadi
        self.is_staff = self.kind == Kind.STAFF
        if self.is_staff:
            self.email = (self.email or "").strip().lower()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.full_name or '—'} ({self.phone})"

    @property
    def is_candidate(self):
        return self.kind == Kind.CANDIDATE


class CitizenProfile(models.Model):
    """IIV bazasidagi shaxs ma'lumotlari. Talaba o'zgartira olmaydi."""

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="citizen")
    pinfl = models.CharField("JShShIR", max_length=14, unique=True, validators=[pinfl_validator])
    passport_series = models.CharField("pasport seriyasi", max_length=2)
    passport_number = models.CharField("pasport raqami", max_length=7)
    last_name = models.CharField("familiya", max_length=100)
    first_name = models.CharField("ism", max_length=100)
    middle_name = models.CharField("otasining ismi", max_length=100, blank=True)
    birth_date = models.DateField("tug'ilgan sana", null=True, blank=True)
    sex = models.CharField("jinsi", max_length=1, blank=True)
    birth_place = models.CharField("tug'ilgan joyi", max_length=255, blank=True)
    passport_issued_by = models.CharField("pasport bergan idora", max_length=255, blank=True)
    passport_expires = models.DateField("pasport amal qilish muddati", null=True, blank=True)
    verified_at = models.DateTimeField("IIV tasdiqlagan vaqt", default=timezone.now)

    class Meta:
        verbose_name = "IIV ma'lumoti"
        verbose_name_plural = "IIV ma'lumotlari"

    def __str__(self):
        return f"{self.pinfl} — {self.full_name}"

    @property
    def full_name(self):
        return " ".join(p for p in (self.last_name, self.first_name, self.middle_name) if p)

    @property
    def passport(self):
        return f"{self.passport_series} {self.passport_number}"
