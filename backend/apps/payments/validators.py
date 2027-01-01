"""Field validators shared by the payment models, free of any model import."""
from django.core.validators import RegexValidator


currency_validator = RegexValidator(
    regex=r"^[a-z]{3}$",
    message="Default currency must be a three-letter lowercase ISO currency code.",
)
