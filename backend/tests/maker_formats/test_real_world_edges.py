"""Edge cases real exporters, browsers and operating systems produce (EP-14 follow-up)."""
import struct
import unicodedata

import pytest

from apps.maker_formats.errors import FormatError
from apps.maker_formats.range_reader import BytesReader
from apps.maker_formats.registry import REGISTRY, extension_from_name, resolve_spec
from apps.maker_formats.validation import validate


def _stl(facets, trailer=b"", header=b"solid exported"):
    return header.ljust(80, b" ") + struct.pack("<I", facets) + b"\0" * 50 * facets + trailer


@pytest.mark.parametrize("data", [_stl(1), _stl(1, b"\n"), _stl(3, b"\0" * 49)])
def test_binary_stl_accepts_one_facet_and_short_trailers(data):
    validate(BytesReader(data), REGISTRY["stl", "binary"])


@pytest.mark.parametrize("data", [_stl(0), _stl(0, b"\0" * 30), _stl(2)[:-1], _stl(2, b"\0" * 50)])
def test_binary_stl_still_refuses_empty_truncated_or_padded_files(data):
    with pytest.raises(FormatError):
        validate(BytesReader(data), REGISTRY["stl", "binary"])


def test_uppercase_ascii_stl_is_accepted():
    data = (b"SOLID PART\n FACET NORMAL 0 0 1\n  OUTER LOOP\n   VERTEX 0 0 0\n   VERTEX 1 0 0\n"
            b"   VERTEX 0 1 0\n  ENDLOOP\n ENDFACET\nENDSOLID PART\n")
    validate(BytesReader(data), REGISTRY["stl", "ascii"])


def test_windows_1252_model_text_is_accepted_but_control_bytes_are_not():
    validate(BytesReader("v 1 2 3\nusemtl Terraindæk\n".encode("cp1252")), REGISTRY["obj", "obj"])
    for data in (b"v 1 2 3\n\xff\x01", b"v 1 2 3\n\xe6\x00"):
        with pytest.raises(FormatError):
            validate(BytesReader(data), REGISTRY["obj", "obj"])


def test_utf8_only_formats_do_not_fall_back_to_windows_1252():
    with pytest.raises(FormatError):
        validate(BytesReader(b"(kicad_pcb (version 1) \xe6)"), REGISTRY["kicad_pcb", "kicad_pcb"])


@pytest.mark.parametrize("doctype", [
    b'<!DOCTYPE svg PUBLIC "-//W3C//DTD SVG 1.1//EN" "http://www.w3.org/Graphics/SVG/1.1/DTD/svg11.dtd">',
    b'<!DOCTYPE svg PUBLIC "-//W3C//DTD SVG 1.0//EN" "http://www.w3.org/TR/2001/REC-SVG-20010904/DTD/svg10.dtd">',
])
def test_w3c_svg_public_doctype_is_accepted(doctype):
    data = b'<?xml version="1.0"?>\n' + doctype + b'\n<svg xmlns="http://www.w3.org/2000/svg"><path d="M0 0"/></svg>'
    validate(BytesReader(data), REGISTRY["svg", "svg"])


@pytest.mark.parametrize("doctype", [
    b'<!DOCTYPE svg PUBLIC "-//W3C//DTD SVG 1.1//EN" "http://evil.example/svg11.dtd">',
    (b'<!DOCTYPE svg PUBLIC "-//W3C//DTD SVG 1.1//EN" "http://www.w3.org/Graphics/SVG/1.1/DTD/svg11.dtd" '
     b'[<!ENTITY ns_svg "http://www.w3.org/2000/svg">]>'),
    b'<!DOCTYPE svg SYSTEM "http://www.w3.org/Graphics/SVG/1.1/DTD/svg11.dtd">',
])
def test_other_svg_doctypes_stay_refused(doctype):
    data = b'<?xml version="1.0"?>\n' + doctype + b'\n<svg xmlns="http://www.w3.org/2000/svg"/>'
    with pytest.raises(FormatError):
        validate(BytesReader(data), REGISTRY["svg", "svg"])


@pytest.mark.parametrize("name", [unicodedata.normalize("NFD", "Café bracket.stl"), "bracket_½in.stl",
                                  "m²-plate.svg", "മേക്കർ.stl"])
def test_real_display_names_are_accepted(name):
    assert extension_from_name(name) in {"stl", "svg"}


@pytest.mark.parametrize("name", ["a／b.stl", "a：b.stl", "a\u202e.stl", ".hidden.stl", "x.stl.", "a\uff0estl", "a\ufe52stl", "a\u2024stl"])
def test_separator_lookalikes_and_controls_stay_refused(name):
    with pytest.raises(FormatError, match="invalid_filename"):
        extension_from_name(name)


@pytest.mark.parametrize("filename,group,subtype,mime", [
    ("gerbers.zip", "hardware-pcb", "gerber", "application/x-zip-compressed"),
    ("bom.csv", "hardware-pcb", "bom", "application/vnd.ms-excel"),
    ("part.obj", "fab-3dprint", "obj", "application/x-tgif"),
    ("plan.dwg", "hardware-cad", "dwg", "application/acad"),
    ("house.skp", "hardware-cad", "sketchup", "application/vnd.koan"),
])
def test_operating_system_mime_aliases_are_accepted(filename, group, subtype, mime):
    resolve_spec(filename, group=group, subtype=subtype, declared_mime=mime)


@pytest.mark.parametrize("mime", ["text/html", "image/svg+xml", "application/javascript"])
def test_active_mime_declarations_stay_refused_for_models(mime):
    with pytest.raises(FormatError, match="mime_mismatch"):
        resolve_spec("part.stl", group="fab-3dprint", subtype="binary", declared_mime=mime)
