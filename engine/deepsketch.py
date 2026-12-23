"""Read unresized DeepSketch CLI polylines for visual review only."""
import re
from xml.etree import ElementTree as ET


_SVG = "{http://www.w3.org/2000/svg}"
_LIMIT = 8 * 1024 * 1024
_NUMBER = r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?"
_POINT = re.compile(rf"([ML])\s*({_NUMBER})(?:\s*,\s*|\s+)({_NUMBER})\s*")


def read_strokes(path, width, height):
    """Return source-pixel strokes or reject the entire overlay."""
    with path.open("rb") as stream:
        raw = stream.read(_LIMIT + 1)
    if len(raw) > _LIMIT or b"<!" in raw or b"\0" in raw:
        raise ValueError("Expected plain SVG under 8 MiB without declarations or comments.")
    try:
        root = ET.fromstring(raw.decode("utf-8-sig"))
    except (ET.ParseError, UnicodeError) as exc:
        raise ValueError("Invalid UTF-8 SVG.") from exc

    # predict_s1 crops the right and bottom before doubling the canvas.
    w, h = width // 8 * 16, height // 8 * 16
    if root.tag != _SVG+"svg" or "transform" in root.attrib or "style" in root.attrib:
        raise ValueError("Expected an untransformed SVG.")
    box = root.get("viewBox", "").replace(",", " ").split(maxsplit=4)
    if not w or not h or len(box) != 4 or list(map(float, box)) != [0, 0, w, h]:
        raise ValueError(f"Expected viewBox 0 0 {w} {h} for this image.")

    strokes = []
    remaining = 250_000
    for node in root:
        if node.tag == _SVG+"defs" and not len(node):
            continue
        if (node.tag != _SVG+"path" or len(node) or "transform" in node.attrib
                or "style" in node.attrib or node.get("fill") != "none"):
            raise ValueError("Only direct, unfilled SVG paths are supported.")
        data = node.get("d", "").strip()
        pos = 0
        points = []
        while pos < len(data):
            match = _POINT.match(data, pos)
            if not match or match[1] != ("L" if points else "M"):
                raise ValueError("Expected absolute M/L polylines. Use RDP without Bézier fitting.")
            x, y = float(match[2]), float(match[3])
            if not (0 <= x <= w and 0 <= y <= h):
                raise ValueError("Stroke outside the expected canvas.")
            points.append((x/2, y/2))
            pos = match.end()
            remaining -= 1
            if remaining < 0:
                raise ValueError("Too many stroke points for review.")
        if len(points) < 2 or len(strokes) >= 10000:
            raise ValueError("Empty stroke or more than 10,000 paths.")
        strokes.append(points)
    if not strokes:
        raise ValueError("No DeepSketch strokes found.")
    return strokes
