from unittest.mock import create_autospec
from pkgutil import resolve_name
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import Mock
import warnings
from zipfile import ZipFile

from PIL import Image

from apps.card_designs import images, job_outputs


def test_artwork_conversion_discards_embedded_metadata():
    source = BytesIO()
    Image.new("RGB", (2, 2)).save(source, format="PNG", icc_profile=b"sample ICC profile bytes")
    png, width, height, _mean = images.normalise(source.getvalue())
    assert (width, height) == (2, 2)
    with Image.open(BytesIO(png)) as result:
        assert "icc_profile" not in result.info


def test_final_zip_keeps_each_card_when_a_part_has_duplicate_filenames(monkeypatch):
    part = BytesIO()
    with ZipFile(part, "w") as contents, warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        contents.writestr("card.pdf", b"first holder")
        contents.writestr("card.pdf", b"second holder")
    monkeypatch.setattr("apps.tenant_migration.gate_runtime.assert_write_allowed", create_autospec(resolve_name("apps.tenant_migration.gate_runtime.assert_write_allowed")))
    monkeypatch.setattr(job_outputs, "get_bytes", lambda key: part.getvalue())
    store = Mock()
    monkeypatch.setattr(job_outputs, "put_bytes", store)
    job = SimpleNamespace(makerspace_id=1, pk=2, kind="zip", parts=["part"])
    result = job_outputs.assemble(job)
    key, data, content_type = store.call_args.args
    assert result == (key, len(data), "application/zip")
    assert content_type == "application/zip"
    with ZipFile(BytesIO(data)) as output:
        assert output.namelist() == ["card.pdf", "card-2.pdf"]
        assert output.read("card.pdf") == b"first holder"
        assert output.read("card-2.pdf") == b"second holder"
    second_key, _, _ = job_outputs.assemble(job)
    assert key.startswith("card-jobs/1/2/result-") and second_key.startswith("card-jobs/1/2/result-")
    assert key != second_key
