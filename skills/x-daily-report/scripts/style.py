"""Local visual identity. No external services or inference about the person."""
import colorsys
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
    h, paper_h = hue / 360, hue / 360
    dark = False
    if avatar:
        small = photo(avatar).resize((96, 96))
        base = Image.new("RGB", small.size, "#FFFFFF")
        base.paste(small, mask=small.getchannel("A"))
        # Use relative image coverage, so a small black outline does not trigger dark mode.
        dark = sum(max(pixel) < 80 for pixel in base.getdata()) > .48 * base.width * base.height
        palette = base.quantize(16).convert("RGB").getcolors()
        def hls(rgb):
            return colorsys.rgb_to_hls(*(v/255 for v in rgb))
        paper_h = hls(max(palette)[1])[0]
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
    if dark:
        return dict(theme=category, motif=motif, dark=True, ink="#FFF9EE",
                    accent=hexcolor(h,.99,.59), soft=hexcolor(h,.12,.153),
                    paper="#111113", light=hexcolor(h,.97,.69))
    return dict(theme=category, motif=motif, ink=hexcolor(h,.54,.155),
                accent=hexcolor(h,.63,.337), soft=hexcolor(h,.42,.913),
                paper=hexcolor(paper_h,.30,.972), light=hexcolor(h,.87,.835))


def motif(draw, kind, x, y, color):
    def line(coords):
        draw.line([(2*(x+a), 2*(y+b)) for a,b in coords], fill=color, width=6, joint="curve")
    if kind == "pulse":
        line([(0,24),(36,24),(47,12),(62,42),(77,0),(91,24),(138,24)])
    elif kind == "book":
        line([(0,0),(43,11),(86,0),(86,32),(43,43),(0,32),(0,0)])
        line([(43,11),(43,43)])
    elif kind == "bars":
        for i in range(6):
            line([(i*16,42),(i*16,37-7*i)])
    elif kind == "grid":
        for i in range(6):
            for j in range(3):
                a,b = x+i*20, y+j*16
                draw.rectangle((a*2,b*2,a*2+10,b*2+10), fill=color)
    else:
        for i in range(4):
            a = (x+i*22)*2
            draw.ellipse((a,y*2,a+82,y*2+82),outline=color,width=4)
