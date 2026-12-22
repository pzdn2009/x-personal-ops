"""Local visual identity. No external services or inference about the person."""
import colorsys
import hashlib
import json
from pathlib import Path
import re
from PIL import Image, ImageOps

ZH = json.loads((Path(__file__).resolve().parents[1] / "assets/zh.json").read_text(encoding="utf-8"))

# Category, matching terms, fallback hue and motif.
THEMES = {
    "health": (r"health|medicine|fitness", 171, "pulse"),
    "tech": (r"\bai\b|agent|developer|software|tech|technology", 225, "grid"),
    "education": (r"education|teacher|learning", 31, "book"),
    "reading": (r"meditation|reading", 153, "rings"),
    "investing": (r"invest|finance", 201, "bars"),
    "general": (r"", 19, "rings"),
}


def theme_id(value):
    # Accept legacy theme names in existing archives.
    return next((k for k, v in ZH["themes"].items() if v["alias"] == value), value)


def photo(path):
    with Image.open(path, formats=["PNG", "JPEG", "WEBP"]) as source:
        if source.width * source.height > 25000000:
            raise ValueError("Avatar exceeds 25 megapixels")
        return ImageOps.fit(ImageOps.exif_transpose(source).convert("RGBA"), (820, 820),
                            method=Image.Resampling.LANCZOS)


def hexcolor(h, s, light):
    return "#" + "".join(f"{round(c*255):02X}" for c in colorsys.hls_to_rgb(h, light, s))


def identity(bio, avatar=None, theme=None):
    category = theme_id(theme) or next(k for k, (pattern, _, _) in THEMES.items()
                             if re.search(pattern, bio, re.I) or re.search(ZH["themes"][k]["terms"], bio))
    _, hue, motif = THEMES[category]
    h = hue / 360
    dark = False
    if avatar:
        small = photo(avatar).resize((96, 96))
        base = Image.new("RGB", small.size, "#FFFFFF")
        base.paste(small, mask=small.getchannel("A"))
        # Use relative image coverage, so a small black outline does not trigger dark mode.
        dark = sum(max(pixel) < 80 for pixel in base.getdata()) > .48 * base.width * base.height
        def hls(rgb):
            return colorsys.rgb_to_hls(*(v/255 for v in rgb))
        bins = {}
        for rgb in base.getdata():
            color, light, sat = hls(rgb)
            if .11 < light < .87 and sat > .17:
                bins.setdefault(int(color*24), []).append((sat, color))
        ranked = [(sum(s for s,_ in group)/len(group) * len(group)**.12,
                   sum(hue for _,hue in group)/len(group))
                  for group in bins.values() if len(group) > 95]
        if ranked:
            h = max(ranked)[1]
    # The portrait controls the highlights, while contrast stays constant across accounts.
    return dict(theme=category, motif=motif, dark=dark, edition=2, paper="#FFF9ED",
                ink="#121416", accent=hexcolor(h, .99, .49),
                deep=hexcolor(h, .97, .31 if not .12 < h < .55 else .22),
                soft=hexcolor(h, .98, .899), light="#92E5B9")


def spark(draw, x, y, radius, color):
    """Four concave arcs meeting at the tips of a print-style star."""
    from math import cos, sin, pi
    points = []
    for sx, sy in ((1,-1),(1,1),(-1,1),(-1,-1)):
        for i in range(21):
            angle = (20-i if sx == sy else i) * pi / 40
            points.append((round(x + sx * radius * (1-cos(angle))),
                           round(y + sy * radius * (1-sin(angle)))))
    draw.polygon(points, fill=color)

def portrait_id(path):
    """Fingerprint the normalized image, including cached PNG copies."""
    return hashlib.sha256(photo(path).tobytes()).hexdigest()


def design_path(root, data):
    handle = data["handle"].lstrip("@").lower()
    mode, lang = data.get("mode", "personal"), data.get("lang", "zh")
    if not re.fullmatch("[a-z0-9_]{1,15}", handle) or mode not in ("personal", "public", "period", "csv") or lang not in ("zh", "en"):
        raise ValueError("Invalid design target")
    path = Path(root).expanduser().resolve() / handle / "design" / f"{mode}-{lang}.json"
    if path.resolve() != path:
        raise ValueError("Use a local design folder without symlinks")
    return path


def save_design(root, data, avatar, brief, background, labels):
    """Persist the agent's first composition without replacing an existing variant."""
    spec = design_path(root, data)
    art = spec.with_suffix(".png")
    if not brief.strip() or background.size != (2400, 3000) or not 1 <= len(labels) <= 96:
        raise ValueError("Provide a design brief, a 2400 x 3000 image and live labels")
    layout = dict(handle=data["handle"], portrait=portrait_id(avatar), brief=brief, labels=labels)
    layout["defaults"] = {k: data[k] for k in ("name", "name_en", "topics", "topics_en") if data.get(k)}
    body = json.dumps(layout, ensure_ascii=False, indent=2).encode("utf-8")
    if len(body) > 65536:
        raise ValueError("Shorten the design specification")
    spec.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if spec.exists() or art.exists():
        raise FileExistsError("Reuse the saved account design")
    with art.open("xb") as f:
        try:
            background.convert("RGB").save(f, "PNG")
            with spec.open("xb") as out:
                out.write(body)
        except BaseException:
            art.unlink()
            raise
    return spec


def account_art(root, data, avatar, required=False):
    """Only read the target's local, non-executable layout for this mode and language."""
    spec = design_path(root, data)
    handle = data["handle"].lstrip("@").lower()
    if not spec.exists():
        if required:
            raise ValueError(f"Design missing at {spec}. Follow the skill's first-use workflow")
        return None
    if spec.resolve() != spec or spec.stat().st_size > 65536:
        raise ValueError("Check the local design path and size")
    layout = json.loads(spec.read_text(encoding="utf-8"))
    if layout["handle"].lstrip("@").lower() != handle:
        raise ValueError("The design belongs to a different account")
    if avatar and layout["portrait"] != portrait_id(avatar):
        raise ValueError("Avatar changed. Review the account design before rendering")
    if layout.get("base") == "editorial":
        return None
    if not layout.get("labels"):
        raise ValueError("The design needs live labels")
    art = spec.with_suffix(".png")
    if art.resolve() != art:
        raise ValueError("Use a local PNG in the design folder")
    with Image.open(art, formats=["PNG"]) as bg:
        if bg.size != (2400, 3000):
            raise ValueError("Use a 2400 x 3000 account background")
        return bg.convert("RGB"), layout["labels"], layout.get("defaults", {})
