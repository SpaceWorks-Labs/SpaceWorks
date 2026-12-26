"""Build-only Noto Sans CJK TrueType instancing (upstream OFL release Sans2.004).

The Debian CJK package has CFF outlines. ReportLab requires glyf outlines:
https://github.com/notofonts/noto-cjk/blob/Sans2.004/Sans/README.md
"""

import hashlib
import json
import time
from http.client import HTTPException
from io import BytesIO
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import urlopen

from fontTools import subset
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont

from apps.operations.printable_fonts import BUNDLED_FONT_ROOT, fallback_chain, font_cmap, font_paths
from apps.card_designs.fonts import CANVAS_FONT_ROOT, code_ranges

REVISION = "523d033d6cb47f4a80c58a35753646f5c3608a78"
BASE = f"https://raw.githubusercontent.com/notofonts/noto-cjk/{REVISION}"
# The commit pin fixes the path; these digests fix the bytes, so a rewritten upstream file fails the build.
SHA256 = {
    "SC": "d68bafcb48a2707749396aa12bbbd833cb70401f3a9a689fd2902c7e0d295964",
    "TC": "ac091cc8cd19e848202afc8fe6d3809b4526c8fdbdb4be82da20c4f785949591",
    "JP": "f4b373b226668ee33a6e54b02823dcd2d1209f17159f777421ae8c2275160369",
    "KR": "9e1d729e7e2b36f9ef439da102f8c134c10aabe46f1c843bf0aca5c043b86f76",
    "LICENSE": "6a73f9541c2de74158c0e7cf6b0a58ef774f5a780bf191f2d7ec9cc53efe2bf2",
}
CJK_RANGES = ((0x1100, 0x11FF), (0x2E80, 0xA4CF), (0xA960, 0xA97F), (0xAC00, 0xD7FF), (0xF900, 0xFAFF),
              (0xFE10, 0xFE6F), (0xFF00, 0xFFEF), (0x16FE0, 0x18DFF), (0x1AFF0, 0x1B2FF),
              (0x1F200, 0x1F2FF), (0x20000, 0x323AF))
SUBSET_SIZE = 512
# A busy font server must not fail a whole build: seconds to wait before each further try.
RETRY_WAITS = (5, 15, 30, 60)
BUSY = {408, 425, 429, 500, 502, 503, 504}


def canvas_subsets(bold):
    """Partition exact cmap coverage in the same precedence order as the PDF fallback."""
    remaining = {code for first, last in CJK_RANGES for code in range(first, last + 1)}
    for filename in fallback_chain("sans", bold):
        covered = remaining.intersection(font_cmap(filename))
        remaining.difference_update(covered)
        ordered = sorted(covered)
        for offset in range(0, len(ordered), SUBSET_SIZE):
            yield filename, ordered[offset:offset + SUBSET_SIZE]


def bundle_canvas_fonts():
    folder = CANVAS_FONT_ROOT
    folder.mkdir(parents=True, exist_ok=True)
    manifest = {"regular": [], "bold": []}
    options = subset.Options(layout_features=["*"], name_IDs=[0, 1, 2, 3, 4, 5, 6, 13, 14])
    for bold, label in ((False, "regular"), (True, "bold")):
        for index, (filename, codes) in enumerate(canvas_subsets(bold)):
            with TTFont(font_paths()[filename], lazy=True, recalcTimestamp=False) as font:
                partition = subset.Subsetter(options)
                partition.populate(unicodes=codes)
                partition.subset(font)
                output = BytesIO()
                font.save(output)
            data = output.getvalue()
            name = f"{label}-{index}-{hashlib.sha256(data).hexdigest()[:12]}"
            (folder / f"{name}.ttf").write_bytes(data)
            manifest[label].append({"id": name, "ranges": code_ranges(codes)})
    (folder / "coverage.json").write_text(json.dumps(manifest, separators=(",", ":")), encoding="utf-8")
    (folder / "OFL-Noto-CJK.txt").write_bytes((BUNDLED_FONT_ROOT / "OFL-Noto-CJK.txt").read_bytes())
    for package in ("fonts-noto-core", "fonts-noto-extra"):
        licence = Path("/usr/share/doc") / package / "copyright"
        if licence.is_file():
            (folder / f"{package}-copyright.txt").write_bytes(licence.read_bytes())


def _download(url, *, limit, timeout):
    """The bytes of `url`. A busy or unreachable server is asked again; a clear refusal such as 404 is not."""
    for wait in (*RETRY_WAITS, None):
        try:
            with urlopen(url, timeout=timeout) as response:
                data = response.read(limit + 1)
            break
        except (OSError, HTTPException) as error:
            if wait is None or (isinstance(error, HTTPError) and error.code not in BUSY):
                raise
            print(f"{url}: {error}. Trying again in {wait} seconds.", flush=True)
            time.sleep(wait)
    if len(data) > limit:
        raise RuntimeError("CJK font download exceeds its bound.")
    return data


def _verified(data, name):
    if hashlib.sha256(data).hexdigest() != SHA256[name]:
        raise RuntimeError(f"{name} font download does not match its pinned digest.")
    return data


def bundle():
    BUNDLED_FONT_ROOT.mkdir(parents=True, exist_ok=True)
    for region in ("SC", "TC", "JP", "KR"):
        url = f"{BASE}/Sans/Variable/TTF/Subset/NotoSans{region}-VF.ttf"
        data = _verified(_download(url, limit=40 * 1024 * 1024, timeout=60), region)
        for weight, value in (("Regular", 400), ("Bold", 700)):
            with TTFont(BytesIO(data)) as font:
                if "glyf" not in font:
                    raise RuntimeError("CJK font must have embeddable TrueType outlines.")
                static = instantiateVariableFont(font, {"wght": value}, inplace=True)
                names = {1: f"Noto Sans {region}", 2: weight,
                         4: f"Noto Sans {region} {weight}", 6: f"NotoSans{region}-{weight}"}
                for record in static["name"].names:
                    if record.nameID in names:
                        record.string = names[record.nameID]
                static.save(BUNDLED_FONT_ROOT / f"NotoSans{region}-{weight}.ttf")
    licence = _verified(_download(f"{BASE}/LICENSE", limit=65536, timeout=30), "LICENSE")
    (BUNDLED_FONT_ROOT / "OFL-Noto-CJK.txt").write_bytes(licence)


if __name__ == "__main__":
    bundle()
    bundle_canvas_fonts()
