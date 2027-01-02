"""Discover every Python safe-HTML bypass and exercise its output boundary."""
import ast
from functools import lru_cache
from html.parser import HTMLParser
from pathlib import Path
import re
from types import SimpleNamespace
from unittest.mock import patch
from uuid import UUID
from xml.etree import ElementTree

import pytest
from django.test import override_settings

from tests.census.corpus_census_D09 import MARKUP, TEXT_CORPUS, UNICODE

pytestmark = pytest.mark.area_api_contract
BACKEND = Path(__file__).resolve().parents[2]
# These are cases, not exemptions: even generated SVG has executable assertions.
CASES = {
    ("apps/boxes/admin.py", "BoxAdmin.qr_preview"): "segno",
    ("apps/boxes/admin.py", "QrCodeAdmin.qr_preview"): "qr",
    ("apps/integrations/sandbox_templates.py", "render_tenant"): "space-template",
    ("apps/inventory/admin_assets.py", "InventoryAssetAdmin.qr_preview"): "qr-label",
}
EXEMPTIONS = {}


@lru_cache(maxsize=1)
def bypasses():
    result = []
    for file in sorted((BACKEND / "apps").rglob("*.py")):
        tree = ast.parse(file.read_text(encoding="utf-8-sig"))
        aliases = {"mark_safe", "SafeString", "SafeText"}
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module == "django.utils.safestring":
                aliases.update(alias.asname or alias.name for alias in node.names)

        def visit(node, owner=""):
            if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                owner = f"{owner}.{node.name}".lstrip(".")
            if isinstance(node, ast.Call):
                name = node.func.id if isinstance(node.func, ast.Name) else getattr(node.func, "attr", "")
                if name in aliases:
                    result.append((file.relative_to(BACKEND).as_posix(), owner))
            for child in ast.iter_child_nodes(node):
                visit(child, owner)

        visit(tree)
    return tuple(result)


def test_every_safe_html_bypass_has_a_case_and_no_duplicate_sink_is_hidden():
    live = bypasses()
    assert len(live) == len(set(live)), "A second safe-HTML bypass needs its own case identity"
    assert set(live) == set(CASES) | set(EXEMPTIONS)
    assert set(CASES).isdisjoint(EXEMPTIONS)
    assert all(reason.strip() and "\n" not in reason for reason in EXEMPTIONS.values())


def test_no_html_template_disables_escaping_without_a_reviewed_case():
    found = []
    for root in (BACKEND / "templates", BACKEND / "apps"):
        for file in root.rglob("*.html"):
            text = file.read_text(encoding="utf-8-sig")
            for match in re.finditer(r"\|\s*(?:safe|safeseq)\b|{%\s*autoescape\s+off\b", text):
                found.append((file.relative_to(BACKEND).as_posix(), text.count("\n", 0, match.start()) + 1))
    assert found == []


@pytest.mark.parametrize("text", [MARKUP, '\"><svg onload=alert(1)>', UNICODE])
def test_asset_qr_labels_escape_persisted_text_before_mark_safe(text):
    from apps.boxes.qr_render import render_qr_label_svg

    rendered = render_qr_label_svg("D09 fixed QR payload", text)
    root = ElementTree.fromstring(rendered)
    assert [node.tag.rsplit("}", 1)[-1] for node in root] == ["rect", "image", "text"]
    label = root.find("{http://www.w3.org/2000/svg}text")
    assert label.text == text
    assert MARKUP not in rendered
    assert [(key, value) for node in root.iter() for key, value in node.attrib.items()
            if key.lower().startswith("on")] == []


@pytest.mark.parametrize("text", [MARKUP, '\"><svg onload=alert(1)>', UNICODE])
def test_values_in_a_space_written_mail_are_escaped_before_the_shipped_frame(text):
    from apps.integrations.sandbox_templates import render_tenant

    source = '{% extends "email/base.html" %}{% block body %}<p title="{{ name }}">{{ name }}</p>{% endblock %}'
    tags = Tags()
    tags.feed(render_tenant(source, {"name": text}, autoescape=True))
    plain = Tags()
    plain.feed(render_tenant(source, {"name": "x"}, autoescape=True))
    assert [name for name, _attrs in tags.tags] == [name for name, _attrs in plain.tags]
    assert ("p", {"title": text}) in tags.tags


@pytest.mark.parametrize("payload", [MARKUP, UNICODE, "../../etc/passwd"])
def test_qr_payloads_are_encoded_as_images_not_interpolated_markup(payload):
    from apps.boxes.qr_render import render_qr_label_svg
    from apps.boxes.admin import BoxAdmin

    generated = BoxAdmin.qr_preview(None, SimpleNamespace(pk=1, code=payload))
    root = ElementTree.fromstring(generated)
    # BoxAdmin.qr_preview uses segno.svg_inline, whose inline HTML SVG has no
    # xmlns. qr_render's standalone SVG below explicitly declares its namespace.
    assert root.tag == "svg"
    assert [node.tag for node in root] == ["path"]
    assert [(key, value) for node in root.iter() for key, value in node.attrib.items()
            if key.lower().startswith("on")] == []
    assert payload not in generated
    root = ElementTree.fromstring(render_qr_label_svg(payload))
    assert [node.tag.rsplit("}", 1)[-1] for node in root] == ["rect", "image"]
    assert root[1].attrib["href"].startswith("data:image/png;base64,")


class Tags(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags = []

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)


class UnsafeImageMarkup(AssertionError):
    """Only the known output-boundary mismatch can satisfy the image xfails."""


IMAGE_CASES = (
    pytest.param("inventory-image"),
    pytest.param("space-image"),
)


@pytest.mark.parametrize("case", IMAGE_CASES)
def test_stored_image_keys_cannot_inject_attributes_into_admin_html(case):
    from apps.inventory.admin_image_uploads import PublicImageAdminMixin
    from apps.makerspaces.admin_images import MakerspaceImageAdminMixin

    key = 'items/1/a.png" onerror="alert(1)'
    with override_settings(PUBLIC_IMAGE_BASE_URL="https://images.example.test"):
        if case == "inventory-image":
            view = PublicImageAdminMixin()
            view.image_field = "image_key"
            rendered = view.image_preview(SimpleNamespace(image_key=key))
        else:
            rendered = MakerspaceImageAdminMixin()._image_preview(key)
    parser = Tags()
    parser.feed(str(rendered))
    expected = [("img", {"src": "https://images.example.test/" + key,
                         "alt": "", "style": "max-width: 180px; max-height: 120px;"})]
    try:
        assert parser.tags == expected
    except AssertionError as error:
        raise UnsafeImageMarkup(str(error)) from error


@pytest.mark.parametrize("payload", TEXT_CORPUS, ids=lambda case: case[0])
def test_public_image_filename_traversal_only_selects_an_extension(payload):
    from apps.inventory.public_image_storage import build_object_key, ext_for

    # Filenames never become object keys. Traversal and Unicode are permitted in
    # the display name; the server chooses kind/tenant/UUID and an allowed suffix.
    with override_settings(PUBLIC_IMAGE_ALLOWED_MIME={"image/png": [".png"]}), patch(
        "apps.inventory.public_image_storage.uuid.uuid4", return_value=UUID(int=9),
    ):
        extension = ext_for("image/png", payload[1] + ".png")
        assert extension == ".png"
        key = build_object_key("items", 17, extension)
    assert key == "items/17/00000000000000000000000000000009.png"
