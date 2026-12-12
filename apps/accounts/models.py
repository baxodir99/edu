import uuid

from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.core.validators import RegexValidator
from django.db import models
from django.utils import timezone

phone_validator = RegexValidator(r"^998\d{9}$", "Telefon 998XXXXXXXXX ko'rinishida bo'lishi kerak.")
pinfl_validator = RegexValidator(r"^\d{14}$", "JShShIR 14 ta raqam.")


class Role(models.TextChoices):
    CANDIDATE = "candidate", "Nomzod"
    MENTOR = "mentor", "Mentor"
    ADMIN = "admin", "Administrator"


STAFF_ROLES = (Role.MENTOR, Role.ADMIN)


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
        extra.update(role=Role.ADMIN, is_superuser=True)
        return self.create_user(phone, password, **extra)


class User(AbstractBaseUser, PermissionsMixin):
    """Hamma foydalanuvchi telefon raqami bilan kiradi (xodimlar ham, /admin/ ga).

    Nomzodning ismi IIV dan olinadi (CitizenProfile); xodimniki qo'lda yoziladi.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    phone = models.CharField("telefon", max_length=12, unique=True, validators=[phone_validator])
    email = models.EmailField("email", blank=True)
    full_name = models.CharField("F.I.Sh.", max_length=255, blank=True)
    role = models.CharField("rol", max_length=16, choices=Role.choices, default=Role.CANDIDATE)
    is_active = models.BooleanField("faol", default=True)
    is_staff = models.BooleanField("admin panelga kiradi", default=False, editable=False)
    date_joined = models.DateTimeField("ro'yxatdan o'tgan", default=timezone.now)

    objects = UserManager()

    USERNAME_FIELD = "phone"
    REQUIRED_FIELDS = []

    class Meta:
        verbose_name = "foydalanuvchi"
        verbose_name_plural = "foydalanuvchilar"
        ordering = ["-date_joined"]

    def save(self, *args, **kwargs):
        # Admin panelga kirish faqat roldan kelib chiqadi
        self.is_staff = self.role in STAFF_ROLES
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.full_name or '—'} ({self.phone})"

    @property
    def is_candidate(self):
        return self.role == Role.CANDIDATE


class CitizenProfile(models.Model):
    """IIV bazasidagi shaxs ma'lumotlari. Nomzod o'zgartira olmaydi."""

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
