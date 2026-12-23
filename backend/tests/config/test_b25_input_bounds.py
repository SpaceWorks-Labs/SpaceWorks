"""backend-B25 F7: a lone surrogate in a byte-bounded field is a 400, not a 500."""
import pytest
from rest_framework import serializers

from apps.core.input_bounds import MaxUtf8BytesValidator


def test_a_lone_surrogate_is_refused_as_invalid_input():
    field = serializers.CharField(validators=[MaxUtf8BytesValidator(79)])
    with pytest.raises(serializers.ValidationError):
        field.run_validation("a\ud800")
