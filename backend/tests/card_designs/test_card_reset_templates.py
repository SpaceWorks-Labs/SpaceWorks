"""backend-B17 S3: every template the designer offers can also be reset to (database-free)."""
import pytest

from apps.card_designs.default_templates import TEMPLATES
from apps.card_designs.serializers import CardDesignResetSerializer


@pytest.mark.parametrize("template", sorted(TEMPLATES))
def test_reset_accepts_every_offered_template(template):
    assert CardDesignResetSerializer(data={"template": template}).is_valid()
