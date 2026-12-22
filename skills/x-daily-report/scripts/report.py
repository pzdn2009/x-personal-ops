"""Offline daily report renderer. All paths are supplied by the caller."""
import argparse
import csv
import json
import math
import os
import re
from datetime import date, datetime
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from style import account_art, ZH, theme_id, THEMES, identity, spark, photo
from history import archive, DAY_FIELDS
from overview import overview

GREEN, SUB = "#207758", "#605B52"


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
    if "verified_goal" in data:
        count(data["verified_goal"], "verified_goal")
        require(mode == "personal" and data["verified_goal"], "Provide a positive personal goal")
    require("active_24h" not in data, "active_24h is only supported in period mode")
    if mode == "public":
        require(data.get("followers") is not None, "Public reports need an exact follower count")
        require(not (data.keys()-{"mode","handle","name","as_of","day","previous","followers","following",
                "sample","pinned","bio","theme","topics","topics_en","name_en","lang","approximate","style"}),
                "Only public fields are allowed")
        require(set(data["day"]) == {"date"}, "Use day.date and put public posts in sample")
        require(not (data.get("previous",{}).keys()-{"as_of","followers","following","approximate"}),
                "Do not include private metrics in a public baseline")
        require(len(data.get("sample", [])) <= 5, "Use up to five posts")
        ids = set()
        for item in data.get("sample",[]) + ([data["pinned"]] if data.get("pinned") else []):
            pid = item["id"]
            require(re.fullmatch(r"[0-9]{1,22}",pid) and pid not in ids, "Invalid or duplicate post ID")
            ids.add(pid)
            if "date" in item:
                require(date.fromisoformat(item["date"]) <= date.fromisoformat(data["day"]["date"]),
                        "The post must precede the snapshot")
            require(not (item.keys()-{"id","date","views","likes","replies","reposts"}),"Use only post IDs and public counts")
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
    # Prefer a semibold local CJK face. No font downloads or bundled typefaces.
    pingfang = Path("/System/Library/AssetsV2").glob("com_apple_MobileAsset_Font*/*/AssetData/PingFang.ttc")
    choices = [(custom, 0)] if custom else [
        *((f, 11) for f in pingfang), (mac + "PingFang.ttc", 11),
        (mac + "Hiragino Sans GB.ttc", 3), (mac + "STHeiti Medium.ttc", 0),
        ("C:/Windows/Fonts/msyhbd.ttc", 0),
        ("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", 2),
        ("/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc", 0),
        ("/usr/share/fonts/google-noto-cjk/NotoSansCJK-Bold.ttc", 2)]
    bold = [(mac + "HelveticaNeue.ttc", 1), ("C:/Windows/Fonts/arialbd.ttf", 0),
            ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 0)]
    heavy = [(mac + "HelveticaNeue.ttc", 9), ("C:/Windows/Fonts/ariblk.ttf", 0),
             ("/usr/share/fonts/truetype/dejavu/DejaVuSansCondensed-Bold.ttf", 0)]
    def pick(options, fallback=None):
        for path, index in options:
            if Path(path).is_file():
                try:
                    ImageFont.truetype(str(path), 20, index=index)
                    return str(path), index
                except OSError:
                    if index:
                        return str(path), 0
        return fallback
    cn = pick(choices, pick(bold) if english and not custom else None)
    require(cn, "Use --font with a TTF, OTF or TTC font for the report language")
    latin = pick(bold, cn)
    return dict(auto=None, body=cn, number=latin, heading=pick(heavy, latin),
                song=pick([(mac+"Supplemental/Songti.ttc",6), ("C:/Windows/Fonts/simsun.ttc",0),
                           ("/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc",2)],cn),
                mono=pick([(mac+"Menlo.ttc",0), ("C:/Windows/Fonts/consola.ttf",0),
                           ("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",0)],latin),
                serif=pick([(mac+"Supplemental/Georgia.ttf",0), ("C:/Windows/Fonts/georgia.ttf",0),
                            ("/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",0)],latin))


def sample_values(posts):
    values = {"sample_count": str(len(posts))}
    for key in ("likes", "replies", "reposts", "views"):
        if posts and all(p.get(key) is not None for p in posts):
            values["sample_" + key] = fmt(sum(p[key] for p in posts))
    if posts and all(p.get("date") for p in posts):
        dates = sorted(p["date"].replace("-", ".") for p in posts)
        values["sample_dates"] = dates[0]
        if dates[0] != dates[-1]:
            end = dates[-1][5:] if dates[-1][:4] == dates[0][:4] else dates[-1]
            values["sample_dates"] += " – " + end
    return values


def render(data, avatar=None, font=None, style=None, *, designs=None, require_design=False):
    validate(data)
    if not style or style.get("edition") != 2:
        style = identity(data.get("bio", ""), avatar, data.get("theme") or (style or {}).get("theme"))
    ink, paper, accent, soft, deep, mint = (style[k] for k in ("ink","paper","accent","soft","deep","light"))
    line, track, muted = "#CCC5B7", "#EAE3D5", "#A99B81"
    en = data.get("lang") == "en"
    faces = fonts(font, en)
    cn, latin, heavy = faces["body"], faces["number"], faces["heading"]
    mode = data.get("mode","personal")
    day, period = data.get("day", {}), data.get("period")
    exported, public = mode == "csv", mode == "public"
    now = None if period or exported else stamp(data["as_of"])
    handle = data["handle"].lstrip("@")
    canvas = Image.new("RGB", (2400, 3000), paper)
    draw = ImageDraw.Draw(canvas)
    scale = 2.5

    def tr(text, **values):
        if en and values.get("n") == "1":
            text = {"{n} posts":"1 post", "{n} engagements":"1 engagement",
                    "{n} replies sent":"1 reply sent", "{n} reposts":"1 repost",
                    "{n} profile visits":"1 profile visit", "{n} impressions":"1 impression"}.get(text,text)
        return (text if en else ZH["labels"][text]).format(**values)

    def label(text, x, y, size, width, color=ink, face=None, align=0, weight=0):
        face = face or (latin if en or text.isascii() else cn)
        stroke = round(scale * weight * (.55 if face == latin else .83))
        while size > 8:
            f = ImageFont.truetype(face[0], round(size * scale), index=face[1])
            l, t, r, b = draw.textbbox((0, 0), text, font=f, stroke_width=stroke)
            if r-l <= width * scale:
                draw.text((round(scale*x-l-(r-l)*align), round(scale*y-(t+b)/2)), text,
                          font=f, fill=color, stroke_width=stroke, stroke_fill=color)
                return (r-l)/scale
            size = min(size-0.5, size*width*scale/(r-l))
        raise ValueError("Text too long for this report. Shorten the account name or labels")

    def box(x, y, w, h, color, radius=0):
        if w>0 and h>0:
            draw.rounded_rectangle(tuple(round(a*scale) for a in (x,y,x+w,y+h)),
                                   round(min(w/2,h/2,radius)*scale),fill=color)

    def date_label(dt):
        return tr("{m}/{d}", m=dt.month, d=dt.day)

    def pill(text, color=GREEN, bg="#DCF2DF"):
        w = 178 if len(text) < 11 else 231
        box(907-w,531,w,53,bg,27)
        label(text,907-w/2,558,27,w-25,color,align=.5,weight=.35)

    def bar(title, value, maximum, y, color, current):
        label(title,53,y,26,251,weight=.3)
        if maximum and value is not None:
            box(325,y-11,478,22,track,11)
            box(325,y-11,478 * value/maximum,22,color,11)
        label(fmt(value),904,y,38,97,GREEN if current else ink,latin,1,.55)

    def pair(left, right, y, size=28):
        w = label(left,53,y,size,471,weight=.42)
        box(53+w+17,y-4,8,8,accent,4)
        label(right,53+w+43,y,size,485-w,weight=.42)

    title = data.get("name", "").strip()
    if en:
        title = data.get("name_en") or (title if title.isascii() else "")
    if "@" in title or title.lower() == handle.lower():
        title = ""
    if period:
        start, end = (date.fromisoformat(period[k]) for k in ("start","end"))
        days = (end-start).days+1
        date_text = start.strftime("%Y.%m.%d") + " – " + end.strftime("%m.%d" if start.year==end.year else "%Y.%m.%d")
    else:
        date_text = day["date"].replace("-", ".")
    art = account_art(designs, data, avatar, require_design) if designs or require_design else None
    if art:
        backdrop, layers, defaults = art
        canvas.paste(backdrop)
        topics_key = "topics_en" if en else "topics"
        values = {"handle": "@"+handle, "name": title or defaults.get("name_en" if en else "name", ""),
                  "date": date_text, "topics": data.get(topics_key) or defaults.get(topics_key, "")}
        for src in (data, day, period or {}, data.get("rewards", {})):
            for key, value in src.items():
                if type(value) in (int, float):
                    values[key] = fmt(value) + ("%" if key == "engagement_rate_pct" else "")
        if period:
            values["days"] = str(days)
        if public:
            values.update(sample_values(data.get("sample", [])))
        if now:
            values["time"] = now.strftime("%H:%M %z")
            for key in ("followers", "following", "verified"):
                values[key+"_change"] = fmt(diff(data.get(key), data.get("previous", {}).get(key)), True)
            values["as_of"] = now.isoformat(timespec="minutes", sep=" ")
        if mode == "personal":
            values["net"] = fmt(diff(day.get("follows"),day.get("unfollows")),True)
        if data.get("rewards",{}).get("verified_home_90d") is not None:
            values["verified_home_90d"] = fmt(data["rewards"]["verified_home_90d"])
        for key in ("verified","active_24h"):
            if data.get("followers") and data.get(key) is not None:
                values[key+"_pct"] = f"{data[key]/data['followers']:.1%}"
        if len(layers) > 96:
            raise ValueError("Too many labels in account design")
        for row in layers:
            text = re.sub(r"\{([a-z_0-9]+)\}", lambda m: values.get(m[1], "—"), row["text"])
            if not text.strip():
                continue
            size, width = row["size"], row["width"]
            require(8 < size <= 320 and 0 < width <= 960 and len(text) <= 160, "Check design text dimensions")
            face = faces[row.get("font","auto")]
            align = row.get("align",0)
            angle = row.get("angle",0)
            slant = row.get("slant",0)
            require(0 <= align <= 1 and abs(angle) <= 45 and abs(slant) <= .5, "Invalid label transform")
            color = row["color"]
            require(0 <= row.get("weight",0) <= 4 and 0 <= row["x"] <= 960 and 0 <= row["y"] <= 1200,
                    "Label outside the design area")
            if not (angle or slant):
                label(text,row["x"],row["y"],size,width,color,face,align,row.get("weight",0))
                continue
            layer = Image.new("RGBA", (int((width+size)*scale),int(2*size*scale)))
            draw = ImageDraw.Draw(layer)
            center = (layer.width/2,layer.height/2)
            span = label(text,center[0]/scale,center[1]/scale,size,width,color,face,.5,row.get("weight",0))
            if slant:
                layer = layer.transform(layer.size,Image.Transform.AFFINE,
                            (1,slant,-slant*center[1],0,1,0),Image.Resampling.BICUBIC)
            if angle:
                layer = layer.rotate(angle,Image.Resampling.BICUBIC,expand=True)
            left = (row["x"]+span*(.5-align))*scale-layer.width/2
            canvas.paste(layer,(round(left),round(row["y"]*scale-layer.height/2)),layer)
            draw = ImageDraw.Draw(canvas)
        return canvas

    box(53,46,10,32,accent,4)
    x = 78
    if title:
        x += label(title,x,62,31,250,weight=.46) + 28
    label("@"+handle,x,64,23 if title else 30,575-x,SUB if title else ink,latin,weight=.25)
    label(date_text,906,63,25,302,ink,latin,1,.45)
    box(53,110,854,2,ink)

    total, verified = data.get("followers"), data.get("verified")
    net = diff(day.get("follows"), day.get("unfollows"))
    headline, value = "Followers", fmt(total)
    if exported or (total is None and net is not None):
        headline = "Net follows" if net is not None else "Daily impressions"
        value = fmt(net, True) if net is not None else fmt(day.get("impressions"))
    label(tr(headline),53,168,38,475,weight=.55)
    badge = net is not None and headline=="Followers"
    label(value,45,305,204,326 if badge else 447,ink,heavy,weight=.75)
    if badge:
        box(406,282,110,88,soft,17)
        label(tr("Net today"),461,305,19,94,align=.5,weight=.4)
        label(fmt(net,True),461,344,40,95,deep,latin,.5,.65)
    if public:
        label(tr("Following  ")+fmt(data.get("following")),53,441,29,480,weight=.55)
    elif period:
        label(tr("{days}-day overview",days=days),53,441,29,485,weight=.55)
    elif exported and net is None:
        label(tr("Account activity"),53,441,29,480,weight=.55)
    else:
        pair(tr("New follows")+" "+fmt(day.get("follows")), tr("Unfollows")+" "+fmt(day.get("unfollows")),441)
    if avatar:
        portrait = photo(avatar).resize((805,805),Image.Resampling.LANCZOS)
        mask = Image.new("L",portrait.size)
        ImageDraw.Draw(mask).ellipse((0,0,804,804),fill=255)
        canvas.paste(portrait,(1420,375),Image.composite(portrait.getchannel("A"),Image.new("L",portrait.size),mask))
    else:
        box(568,150,322,322,soft,161)
        label(handle[0].upper(),729,311,166,255,deep,heavy,.5)
    for x,y,r,c in ((559,208,24,ink),(895,406,18,accent),(874,437,8,ink)):
        spark(draw,x*scale,y*scale,r*scale,c)
    box(53,503,854,1.3,line)
    prev = data.get("previous", {})
    last = stamp(prev["as_of"]).astimezone(now.tzinfo) if prev and now else None
    rewards = data.get("rewards", {})
    if exported:
        trend = sorted(data["trend"].items())
        peak = max([1] + [v for _,v in trend if v is not None])
        label(tr("Impressions by day"),53,557,32,540,weight=.7)
        step = 854/len(trend)
        box(53,785,854,1,line)
        for i,(key,v) in enumerate(trend):
            x = 53+step*(i+.5)
            h = 154*(v or 0)/peak
            color = deep if i==len(trend)-1 else SUB
            box(x-29,785-h,58,h,accent if i==len(trend)-1 else muted,6)
            label(fmt(v),x,761-h,24,step-8,color,latin,.5)
            label(key[5:].replace("-","/"),x,820,22,step-8,color,latin,.5)
    elif public:
        label(tr("Change since last snapshot" if prev else "First snapshot"),53,557,32,750,weight=.6)
        if prev:
            for i,(key,title) in enumerate((("followers","Followers"),("following","Following count"))):
                x = 53+i*439
                box(x,615,415,141,soft,18)
                label(tr(title),x+21,655,27,176,weight=.4)
                label(fmt(diff(data.get(key),prev.get(key)),True),x+391,684,52,192,deep,latin,1)
                label(tr("Previous  ")+fmt(prev.get(key)),x+21,710,21,185,SUB)
        else:
            topics = data.get("topics_en" if en else "topics")
            if topics:
                label(topics,53,648,29,836,deep)
            label(tr("Future reports will compare follower and following counts."),53,718 if topics else 673,28,848,SUB)
        note = tr("Since ")+last.strftime("%Y.%m.%d %H:%M") if last else tr("Public profile snapshot")
        label(note,53,815,24,850)
    else:
        share = f"{verified/total:.1%}" if total and verified is not None else None
        heading = tr("Verified share")+" "+share if share else tr("Audience breakdown")
        label(heading,53,557,33,595,weight=.55)
        goal, active = data.get("verified_goal"), data.get("active_24h")
        compare = last and verified is not None and prev.get("verified") is not None
        if goal and verified is not None:
            if verified >= goal:
                pill(tr("Reached {n}",n=fmt(goal)))
            else:
                pill(tr("Goal {n}",n=fmt(goal)),deep,soft)
        elif active is not None and total:
            pill(tr("Active {pct}",pct=f"{active/total:.1%}"))
        elif compare:
            pill(tr("Verified change {n}",n=fmt(verified-prev["verified"],True)))
        if compare:
            maximum = max(total or 0,prev.get("followers") or 0,verified,prev["verified"])
            for i,(dt,n) in enumerate(((last,prev["verified"]),(now,verified))):
                approx = prev.get("approximate") if not i else data.get("approximate")
                text = date_label(dt)+"   "+("~" if approx else "")+dt.strftime("%H:%M")
                bar(text,n,maximum,635+74*i,GREEN if i else muted,i)
        elif active is not None:
            bar(tr("Verified"),verified,total,635,muted,False)
            bar(tr("24h active followers"),active,total,709,GREEN,True)
        else:
            bar(tr("All followers"),total,total,635,muted,False)
            bar(tr("Verified"),verified,total,709,GREEN,True)
        box(53,764,854,1.3,line)
        if period:
            label(tr("{days}-day impressions",days=days),53,817,26,225,weight=.45)
            label(fmt(period.get("impressions")),407,817,37,166,ink,latin,1,.6)
            label(tr("Engagement rate"),515,817,26,195,weight=.45)
            rate = period.get("engagement_rate_pct")
            label(fmt(rate)+("%" if rate is not None else ""),905,817,37,166,ink,latin,1,.6)
        elif rewards.get("verified_home_90d") is not None or rewards.get("target"):
            label(tr("Verified Home impressions · 90d"),53,817,25,273,weight=.45)
            label(tr("Excl. replies"),338,818,20,125,SUB,weight=.3)
            v = rewards.get("verified_home_90d")
            if isinstance(v,str) and v[-1:] in "KMB":
                v = "≈ "+fmt(round(float(v[:-1])*{"K":1000,"M":1000000,"B":1000000000}[v[-1]]))
            target = rewards.get("target")
            label(fmt(v),710 if target else 905,817,37,232,ink,latin,1,.6)
            if target:
                label(tr("/  {n}",n=fmt(target)),905,818,27,176,SUB,align=1)
        else:
            label(tr("Daily impressions"),53,817,27,363,weight=.5)
            label(fmt(day.get("impressions")),905,817,37,430,ink,latin,1,.6)

    # Fixed black panel with a summary line, detail row and source.
    box(0,874,960,326,ink)
    for y in (958,1127):
        box(53,y,854,1,"#454546")
    if public:
        sample = data.get("sample",[])
        summary = tr("Post sample")
        totals = tr("Across {n} posts",n=len(sample)) if sample else tr("No post sample")
        detail = tr("Original posts")
        extra = tr("Sample totals")
        cells = []
        for k,key in (("views","Views"),("replies","Replies"),("likes","Likes"),("reposts","Reposts")):
            values = [r.get(k) for r in sample]
            cells.append((key,fmt(sum(values) if values and None not in values else None)))
        source = tr("X public profile")
        pin = data.get("pinned")
        if pin:
            summary = tr("Pinned post")
            totals = "   ".join(tr(key)+" "+fmt(pin.get(k)) for k,key in (
                ("views","Views"),("replies","Replies"),("likes","Likes"),("reposts","Reposts")))
            detail = tr("Unpinned posts  /  {n}",n=len(sample))
            extra = tr("Lifetime totals for this sample") if sample else tr("No post sample")
    else:
        metrics = period or day
        def cell(k, title):
            value = metrics.get(k)
            return (title,fmt(value)+("%" if k=="engagement_rate_pct" and value is not None else ""))
        if period:
            summary = tr("{days}-day performance",days=days)
            keys = [("engagements","{n} engagements"),("profile_visits","{n} profile visits")]
            detail, extra = tr("Engagement details"), tr("Period total")
            cells = [cell("replies_received","Replies"),cell("likes","Likes"),cell("reposts","Reposts"),
                     cell("bookmarks","Bookmarks"),cell("shares","Shares")]
            source = tr("X Analytics")
        else:
            summary = tr("Daily performance")
            keys = [("impressions","{n} impressions"),("engagements","{n} engagements"),("posts","{n} posts")]
            detail = tr("Engagement details")
            extra = tr("{n} reposts",n=fmt(day.get("reposts"))) if exported else tr("{n} replies sent",n=fmt(day.get("replies_sent")))
            cells = [cell("engagement_rate_pct","Engagement rate"),cell("profile_visits","Profile visits"),
                     cell("replies_received","Replies received"),cell("likes","Likes received")]
            source = tr("X Analytics CSV" if exported else "X Analytics & monetization" if rewards else "X Analytics")
        totals = "    ·    ".join(tr(key,n=fmt(metrics[k])) for k,key in keys if metrics.get(k) is not None)
        if not period and day.get("reposts" if exported else "replies_sent") is None:
            extra = tr("Daily figures")
    label(summary,53,916,25,281,paper,weight=.4)
    if totals:
        label(totals,905,916,25,551,mint,align=1,weight=.35)
    label(detail,53,997,24,340,paper,weight=.3)
    label(extra,905,997,20,496,"#D9D5CB",align=1,weight=.25)
    step = (854+42)/len(cells)
    for i,(key,value) in enumerate(cells):
        x = 54+step*i
        label(tr(key),x,1046,22,step-37,"#D9D5CB",weight=.25)
        label(value,x,1090,42,step-36,mint,latin,weight=.7)
    label(source,53,1162,19,344,paper,weight=.2)
    if period:
        note = tr("Source: supplied analytics screenshots")
    elif exported:
        note = tr("Data as exported")
    else:
        zone = now.strftime("%z")
        note = tr("As of ~" if data.get("approximate") else "As of ")+date_label(now)+now.strftime(" %H:%M")
        note += "   ·   UTC"+zone[:3]+":"+zone[3:]
    label(note,905,1162,19,491,"#DFDCD3",align=1,weight=.2)
    return canvas


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("data", type=Path)
    cli.add_argument("png", type=Path, nargs="?")
    cli.add_argument("--archive", type=Path, help="Save a daily snapshot under this directory")
    cli.add_argument("--lang", choices=["zh","en"], help="Render one report in Chinese or English")
    cli.add_argument("--handle", help="Confirmed X account for a CSV export")
    cli.add_argument("--date", help="CSV date in YYYY-MM-DD, defaults to the newest row")
    cli.add_argument("--designs", type=Path, help="Root of private per-account designs")
    cli.add_argument("--require-design", action="store_true", help="Prevent accidental generic output")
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
        def draw_report(*params):
            root = args.designs or args.archive or os.environ.get("X_PERSONAL_OPS_HOME") or ".x-personal-ops"
            return render(*params, designs=root, require_design=args.require_design)

        if args.archive:
            require(data.get("mode")!="period","Save multi-day reports to a standalone PNG")
            out=archive(data, args.archive, args.avatar, args.font, draw_report)
            print(out)
            return
        require(not args.png.exists(), f"File exists: {args.png}")
        args.png.parent.mkdir(parents=True, exist_ok=True)
        poster = draw_report(data, args.avatar, args.font)
        with args.png.open("xb") as dest:
            poster.save(dest, "PNG")
        print(args.png)
    except (csv.Error, ValueError, TypeError, KeyError, AttributeError, OSError) as err:
        cli.error(str(err))


if __name__ == "__main__":
    main()
