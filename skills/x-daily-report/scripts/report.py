"""Offline daily report renderer. All paths are supplied by the caller."""
import argparse
import csv
import json
import math
import re
from datetime import date, datetime
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from style import ZH, theme_id, THEMES, identity, motif, photo
from history import archive, DAY_FIELDS
from overview import overview

GREEN, SUB = "#217853", "#605D55"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def count(v, key):
    require(v is None or (type(v) is int and v >= 0), key + " must be a nonnegative integer or null")


def stamp(s):
    t = datetime.fromisoformat(s.replace("Z", "+00:00"))
    require(t.tzinfo is not None, "as_of needs a time zone offset")
    return t


def validate(data):
    require(isinstance(data.get("handle"), str) and re.fullmatch(r"@?[a-zA-Z0-9_]{1,15}", data["handle"]),
            "Confirm the target X handle before rendering")
    name = data.get("name", "")
    require(isinstance(name, str) and len(name) <= 36 and (not name or name.isprintable()),
            "Use a single-line display name of up to 36 characters")
    require(not (data.get("example") or data.get("demo")), "Use verified account data")
    require(type(data.get("approximate",False)) is bool,"approximate must be boolean")
    mode = data.get("mode","personal")
    require(mode in ("personal","public","period","csv"),"Unknown report mode")
    require(data.get("lang","zh") in ("zh","en"),"Choose zh or en")
    for key in ("name_en","topics_en"):
        val = data.get(key,"")
        require(isinstance(val,str) and len(val)<=64 and (not val or val.isprintable()),"Shorten this field - "+key)
    require(("period" in data) == (mode == "period"), "Multi-day totals require period mode")
    require(not data.get("theme") or theme_id(data["theme"]) in THEMES, "Unknown theme")
    require(isinstance(data.get("topics",""),str) and len(data.get("topics","")) <= 32
            and (not data.get("topics") or data["topics"].isprintable()), "Use up to 32 characters on one line for topics")
    if mode == "period":
        allowed = {"mode","name","name_en","handle","theme","bio","topics","topics_en","lang",
                   "followers","verified","active_24h","period"}
        require(not (data.keys() - allowed), "Invalid field for a multi-day report")
        period = data["period"]
        first, last = (date.fromisoformat(period[k]) for k in ("start","end"))
        require(first < last, "The end date must be after the start date")
        require(not (period.keys() - {"start","end","impressions","engagements","engagement_rate_pct",
                "profile_visits","replies_received","likes","reposts","bookmarks","shares"}),"Unknown period metric")
        for k,val in period.items():
            if k=="engagement_rate_pct":
                require(val is None or (type(val) in (float,int) and math.isfinite(val) and val>=0),"Invalid engagement rate")
            elif k not in ("start","end"):
                count(val,k)
        require(any(v is not None for k,v in period.items() if k not in ("start","end")), "Provide at least one period metric")
        total=data.get("followers")
        count(total,"followers")
        for k in ("verified","active_24h"):
            count(data.get(k),k)
            if data.get(k) is not None and total is not None:
                require(data[k] <= total, k+" exceeds total followers")
        return
    require("active_24h" not in data, "active_24h is only supported in period mode")
    if mode == "public":
        require(data.get("followers") is not None, "Public reports need an exact follower count")
        require(not (data.keys()-{"mode","handle","name","as_of","day","previous","followers","following",
                "sample","pinned","bio","theme","topics","topics_en","name_en","lang","approximate","style"}),
                "Only public fields are allowed")
        require(set(data["day"]) == {"date"}, "Use day.date and put public posts in sample")
        require(not (data.get("previous",{}).keys()-{"as_of","followers","following","approximate"}),
                "Do not include private metrics in a public baseline")
        ids = set()
        for item in data.get("sample",[]) + ([data["pinned"]] if data.get("pinned") else []):
            pid = item["id"]
            require(re.fullmatch(r"[0-9]{1,22}",pid) and pid not in ids, "Invalid or duplicate post ID")
            ids.add(pid)
            require(not (item.keys()-{"id","views","likes","replies","reposts"}),"Use only post IDs and public counts")
            for key in ("views","likes","replies","reposts"):
                count(item.get(key),key)
    if mode == "csv":
        trend = data["trend"]
        require(1 <= len(trend) <= 7 and max(trend) == data["day"]["date"], "Invalid CSV date range")
        for key, value in trend.items():
            date.fromisoformat(key)
            count(value, "impressions")
        for key, value in data["day"].items():
            if key not in ("date", "engagement_rate_pct"):
                count(value, key)
        return
    now = stamp(data["as_of"])
    prior = data.get("previous", {})
    if prior:
        require(stamp(prior["as_of"]) < now, "Previous snapshot must precede the current snapshot")
    for record in (data, prior):
        for k in ("followers", "verified","following"):
            count(record.get(k), k)
        if record.get("verified") is not None and record.get("followers") is not None:
            require(record["verified"] <= record["followers"], "Verified count exceeds total followers")
    day = data["day"]
    require(date.fromisoformat(day["date"]) == now.date(), "Report and snapshot dates differ")
    for k in DAY_FIELDS:
        if k != "engagement_rate_pct":
            count(day.get(k), k)
    rate = day.get("engagement_rate_pct")
    require(rate is None or (type(rate) in (float, int) and math.isfinite(rate)
                             and rate >= 0), "Engagement rate must be a nonnegative percentage")
    rewards = data.get("rewards", {})
    value = rewards.get("verified_home_90d")
    if isinstance(value, str):
        require(re.fullmatch(r"[0-9]+(?:[.][0-9]+)?[KMB" + ZH["units"] + "]", value), "Keep the original impression unit")
    else:
        count(value, "verified_home_90d")
    count(rewards.get("target"), "target")
    require(rewards.get("target") != 0, "Target must be positive")
    require(any(v is not None for v in [data.get("followers"), data.get("verified"), value]
                + [day.get(k) for k in DAY_FIELDS]),
            "No reportable values")


def diff(a, b):
    return None if a is None or b is None else a - b


def fmt(n, signed=False):
    if n is None:
        return "—"
    if isinstance(n, str):
        return n
    return format(n, "+," if signed and n > 0 else ",")


def fonts(custom, english=False):
    mac = "/System/Library/Fonts/"
    choices = [custom] if custom else [
        mac + "STHeiti Medium.ttc", "C:/Windows/Fonts/msyhbd.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
        "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
        "/usr/share/fonts/google-noto-cjk/NotoSansCJK-Bold.ttc"]
    cn = next((x for x in choices if Path(x).is_file()), None)
    if not cn and english and not custom:
        cn = next((x for x in ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                   mac+"Supplemental/Arial.ttf", "C:/Windows/Fonts/arial.ttf") if Path(x).is_file()), None)
    require(cn, "Use --font with a TTF, OTF or TTC font for the report language")
    num = next((x for x in [mac + "Supplemental/Arial Black.ttf",
                "C:/Windows/Fonts/ariblk.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]
                if Path(x).is_file()), cn)
    return str(cn), str(num)


def emblem(canvas, avatar):
    art = photo(avatar)
    size = art.width
    mask = Image.new("L", art.size, 0)
    ImageDraw.Draw(mask).ellipse((0, 0, size-1, size-1), 255)
    canvas.paste(art, (1400, 372), Image.composite(art.getchannel("A"), Image.new("L",art.size), mask))


def render(data, avatar=None, font=None, style=None):
    validate(data)
    style = style or identity(data.get("bio",""), avatar, data.get("theme"))
    ink, paper, accent, soft, light = (style[k] for k in ("ink","paper","accent","soft","light"))
    en = data.get("lang") == "en"
    def tr(text, **values):
        return (text if en else ZH["labels"][text]).format(**values)
    cn, num = fonts(font, en)
    dark = style.get("dark", False)
    sub = "#C9C5BE" if dark else SUB
    line = "#39383B" if dark else "#D5CDBF"
    panel = "#222225" if dark else ink
    inverse = ink if dark else paper
    secondary = "#72DEB8" if dark else GREEN
    canvas = Image.new("RGB", (2400, 3000), paper)
    draw = ImageDraw.Draw(canvas)

    def label(s, x, y, size, width, color=ink, face=cn, align=0):
        while size >= 12:
            f = ImageFont.truetype(face, round(size * 2))
            l, t, r, b = draw.textbbox((0, 0), s, font=f)
            if r-l <= 2*width:
                draw.text((2*x-l-(r-l)*align, 2*y-(t+b)/2), s, font=f, fill=color)
                return
            size = min(size-1, size*2*width/(r-l))
        raise ValueError("Text does not fit. Shorten the name or check the numbers")

    def box(x, y, w, h, c, rad=0):
        if w > 0:
            draw.rounded_rectangle((2*x, 2*y, 2*(x+w), 2*(y+h)), radius=min(w,h,rad*2), fill=c)

    mode = data.get("mode","personal")
    period = data.get("period")
    exported = mode == "csv"
    now = None if period or exported else stamp(data["as_of"])
    handle = data["handle"].lstrip("@")
    title = data.get("name", "").strip()
    if en:
        title = data.get("name_en") or (title if title.isascii() else "")
    if "@" in title or title.lower() == handle.lower():
        title = ""
    title = (title + "  @" + handle).strip()
    topics = data.get("topics_en" if en else "topics") or ""
    if period:
        end = period["end"]
        date_text = period["start"] + " — " + (end[5:] if period["start"][:4] == end[:4] else end)
    else:
        date_text = data["day"]["date"].replace("-", ".")
    box(66,54,13,44,accent,6)
    label(title,98,76,41,545)
    motif(draw,style["motif"],660,54,accent)
    label(date_text,1134,77,32,319,sub,align=1)
    box(66,138,1068,3,accent if dark else ink)
    total, verified = data.get("followers"), data.get("verified")
    day = data.get("day", {})
    net = diff(day.get("follows"), day.get("unfollows"))
    headline = "Followers"
    if exported:
        headline = "Net follows" if net is not None else "Daily impressions"
        total = net if net is not None else day["impressions"]
    label(tr(headline),67,217,45,535,sub)
    has_net = mode == "personal" and net is not None
    label(fmt(total, exported and net is not None),60,370,182,425 if has_net else 585,ink,num)
    if avatar:
        emblem(canvas,avatar)
    else:
        # A monogram makes a missing portrait explicit instead of impersonating a profile image.
        box(710,190,400,400,soft,200)
        label(handle[0].upper(),910,386,188,300,accent,cn,.5)
    if has_net:
        box(505,310,164,126,soft,21)
        label(tr("Net today"),587,344,25,146,ink,align=.5)
        label(fmt(net,True),587,399,48,148,accent,num,.5)
    if mode=="public":
        caption=tr("Following  ")+fmt(data.get("following"))
    elif exported and net is None:
        caption = tr("Account activity")
    elif period:
        days=(date.fromisoformat(period["end"])-date.fromisoformat(period["start"])).days+1
        caption=tr("{days}-day overview", days=days)
    else:
        day=data["day"]
        caption=(tr("New follows  ")+fmt(day.get("follows"))+"     "+
                 tr("Unfollows  ")+fmt(day.get("unfollows")))
    label(caption,68,505,37,599)
    if topics:
        label(topics,68,583,28,614,accent)
    box(66,638,1068,2,line)
    prev=data.get("previous",{})
    if prev:
        last=stamp(prev["as_of"]).astimezone(now.tzinfo)
        since=tr("Since ")+(tr("~") if prev.get("approximate") else "")+last.strftime("%Y.%m.%d %H:%M")
    if mode=="public":
        label(tr("Change since last snapshot") if prev else tr("First snapshot"),68,728,41,580)
        if prev:
            label(since,1132,728,28,465,sub,align=1)
            for i,(key,name) in enumerate([("followers",tr("Followers")),("following",tr("Following"))]):
                x=68+542*i
                box(x,802,522,183,soft,20)
                label(name,x+29,853,32,185)
                label(fmt(diff(data.get(key),prev.get(key)),True),x+490,895,70,233,accent,num,1)
                label(tr("Previous  ")+fmt(prev.get(key)),x+29,931,27,220,sub)
        else:
            label(tr("Future reports will compare follower and following counts."),68,854,35,1064,sub)
    elif exported:
        trend = sorted(data["trend"].items())
        peak = max([1] + [value for _, value in trend if value is not None])
        label(tr("Impressions by day"), 68, 705, 41, 620)
        box(68, 981, 1064, 2, line)
        step = 1064 / len(trend)
        for i, (key, value) in enumerate(trend):
            x = 68 + step * (i + .5)
            height = 170 * (value or 0) / peak
            color = accent if i == len(trend) - 1 else sub
            if height:
                box(x-35, 981-height, 70, height, color, 7)
            label(fmt(value), x, 950-height, 29, step-10, color, num, .5)
            label(key[5:].replace("-", "/"), x, 1031, 27, step-10, color, cn, .5)
    else:
        label(tr("Audience"),67,704,42,424)
        if total and verified is not None:
            label(tr("Verified  ")+f"{verified/total:.1%}",1133,704,34,571,secondary,align=1)
        rows=[("followers",tr("All followers"),total,accent),
              ("verified",tr("Verified"),verified,secondary)]
        if period and data.get("active_24h") is not None:
            rows.append(("active_24h",tr("Active · 24h"),data["active_24h"],light if dark else ink))
        for i,(key,name,value,color) in enumerate(rows):
            y=787+i*82
            label(name,68,y,32,235)
            if value is not None and total:
                box(330,y-13,446,26,soft,13)
                box(330,y-13,446*value/total,26,color,13)
            label(fmt(value),965 if prev else 1133,y,39,174,ink,cn,1)
            if prev:
                label(fmt(diff(value,prev.get(key)),True),1133,y,32,150,sub,cn,1)
        if prev:
            label(since,1133,941,26,980,sub,align=1)
        if not period:
            box(66,973,1068,2,line)
            label(tr("Verified Home impressions · 90d"),67,1033,31,388)
            label(tr("Excl. replies"),486,1033,24,142,sub)
            rewards=data.get("rewards",{})
            v=fmt(rewards.get("verified_home_90d"))
            if rewards.get("target"):
                v+="  /  "+fmt(rewards["target"])
            label(v,1133,1033,38,481,ink,cn,1)
    def metric_row(cells, y, color):
        width=1064/len(cells)
        for i,(name,value) in enumerate(cells):
            x=68+width*i
            label(name,x,y,30,width-21,"#D3D1CA")
            label(value,x,y+64,55,width-20,color,num)
    if mode=="public":
        box(0,1055,1200,445,panel)
        sample=data.get("sample",[])
        fields=[("views",tr("Views")),("replies",tr("Replies")),
                ("likes",tr("Likes")),("reposts",tr("Reposts"))]
        if sample:
            n=len(sample)
            label(tr("Unpinned posts  /  {n}", n=n),68,1119,33,533,inverse)
            label(tr("Lifetime totals for this sample"),1132,1119,27,510,light,align=1)
            cells=[]
            for k,t in fields:
                vs=[r.get(k) for r in sample]
                cells.append((t,fmt(None if None in vs else sum(vs))))
            metric_row(cells,1204,light)
        else:
            label(tr("Public profile snapshot"),68,1173,48,1040,light)
        note=tr("Post views and daily account impressions cover different periods.") if sample else tr("New follows and unfollows require account analytics.")
        if data.get("pinned"):
            note=tr("Pinned separately   ")+"    ".join(t+" "+fmt(data["pinned"].get(k)) for k,t in fields)
        label(note,68,1360 if sample else 1304,28,1064,inverse)
        footer=tr("X  /  Public profile")
    else:
        metrics=period or data["day"]
        def cell(key, text_label):
            text=fmt(metrics.get(key))
            if key=="engagement_rate_pct" and text!="—":
                text+="%"
            return (tr(text_label),text)
        y=1023 if period else 1095
        box(0,y,1200,1500-y,panel)
        metric_row([cell("impressions","Impressions" if period else "Daily impressions"),
                    cell("engagements","Engagements"),
                    cell("engagement_rate_pct","Engagement rate"),
                    cell("profile_visits","Profile visits")],y+61,light)
        lower=[cell("replies_received","Replies" if period else "Replies received"),cell("likes","Likes")]
        if period:
            lower.extend([cell("reposts","Reposts"),cell("bookmarks","Bookmarks"),cell("shares","Shares")])
        elif exported:
            lower.extend([cell("reposts","Reposts"),cell("posts","Posts")])
        else:
            lower.extend([cell("posts","Posts"),cell("replies_sent","Replies sent")])
        metric_row(lower,1285 if period else 1297,inverse)
        footer=tr("X  /  Account overview") if period else tr("X  /  Daily report")
    box(68,1410,1064,1,"#646469")
    label(footer,68,1454,27,360,inverse)
    if exported:
        note=tr("Source: X Analytics CSV")
    elif period:
        note=tr("Source: supplied analytics screenshots")
    else:
        note=(tr("As of ~") if data.get("approximate") else tr("As of "))+now.isoformat(timespec="minutes",sep=" ")
    label(note,1132,1454,26,670,inverse,align=1)
    return canvas


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("data", type=Path)
    cli.add_argument("png", type=Path, nargs="?")
    cli.add_argument("--archive", type=Path, help="Save a daily snapshot under this directory")
    cli.add_argument("--lang", choices=["zh","en"], help="Render one report in Chinese or English")
    cli.add_argument("--handle", help="Confirmed X account for a CSV export")
    cli.add_argument("--date", help="CSV date in YYYY-MM-DD, defaults to the newest row")
    cli.add_argument("--avatar", type=Path)
    cli.add_argument("--font", type=Path)
    args = cli.parse_args()
    try:
        if args.data.suffix.lower() == ".csv":
            data = overview(args.data, args.handle, args.date)
        else:
            require(not args.handle and not args.date, "--handle and --date apply to CSV exports only")
            data = json.loads(args.data.read_text(encoding="utf-8-sig"))
        require(bool(args.archive) != bool(args.png), "Provide an output PNG or an archive directory")
        if args.lang:
            data["lang"] = args.lang
        validate(data)
        if args.archive:
            require(data.get("mode")!="period","Save multi-day reports to a standalone PNG")
            out=archive(data, args.archive, args.avatar, args.font, render)
            print(out)
            return
        require(not args.png.exists(), f"File exists: {args.png}")
        args.png.parent.mkdir(parents=True, exist_ok=True)
        poster = render(data, args.avatar, args.font)
        with args.png.open("xb") as dest:
            poster.save(dest, "PNG")
        print(args.png)
    except (csv.Error, ValueError, TypeError, KeyError, AttributeError, OSError) as err:
        cli.error(str(err))


if __name__ == "__main__":
    main()
