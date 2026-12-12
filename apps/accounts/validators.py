import re

from django.core.exceptions import ValidationError

POLICY_TEXT = "Parol kamida 8 ta belgi, bitta katta harf va bitta maxsus belgidan iborat bo'lsin."


class PasswordPolicyValidator:
    """Frontenddagi `passwordStrength().meetsPolicy` bilan bir xil qoida."""

    def validate(self, password, user=None):
        if (
            len(password) < 8
            or not re.search(r"[A-Z]", password)
            or not re.search(r"[^A-Za-z0-9]", password)
        ):
            raise ValidationError(POLICY_TEXT, code="password_policy")

    def get_help_text(self):
        return POLICY_TEXT
