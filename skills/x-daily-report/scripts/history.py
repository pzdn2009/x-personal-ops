"""Local per-account history, isolated by mode and handle."""
import csv
import json
import os
import re
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from style import identity, photo, THEMES, theme_id


DAY_FIELDS = ["follows","unfollows","impressions","engagements","engagement_rate_pct",
                  "profile_visits","replies_received","likes","posts","replies_sent"]


def read(file):
    return json.loads(file.read_text(encoding="utf-8-sig"))


def write(file, obj):
    file.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def timestamp(record):
    return datetime.fromisoformat(record['as_of'].replace("Z","+00:00"))


def records(folder):
    for file in sorted(folder.glob("????-??-??/??????-????/snapshot.json")):
        row = read(file)
        if row["handle"].lower().lstrip("@") == folder.parent.name and row["mode"] == folder.name:
            yield row


def daily(folder):
    # Latest cutoff in each local date wins. Older runs stay available.
    days = {}
    for row in records(folder):
        key = row['day']['date']
        if key not in days or timestamp(row) >= timestamp(days[key]):
            days[key] = row
    tmp = folder / ('.daily-' + uuid4().hex)
    with tmp.open("x",encoding="utf-8-sig",newline="") as f:
        writer=csv.writer(f)
        common = ["date","as_of","approximate","followers","following"]
        public = folder.name == "public"
        metrics = ["views","replies","likes","reposts"]
        extra = (["sample_count"] + [f"sample_{k}" for k in metrics] + [f"pinned_{k}" for k in metrics]
                 if public else ["verified", *DAY_FIELDS, "verified_home_90d", "target"])
        writer.writerow(common + extra)
        for key,row in sorted(days.items()):
            values = [key, timestamp(row).isoformat(), row.get("approximate",False),
                      row.get("followers"), row.get("following")]
            if public:
                sample = row.get("sample",[])
                values.append(len(sample))
                for metric in metrics:
                    cells = [post.get(metric) for post in sample]
                    values.append(sum(cells) if cells and None not in cells else None)
                values.extend((row.get("pinned") or {}).get(k) for k in metrics)
            else:
                rewards = row.get("rewards",{})
                values.extend([row.get("verified"), *[row["day"].get(k) for k in DAY_FIELDS],
                               rewards.get("verified_home_90d"), rewards.get("target")])
            writer.writerow(values)
    os.replace(tmp, folder / "daily.csv")


def archive(data, root, avatar, font, render):
    handle = data.get("handle","").lstrip("@").lower()
    mode = data.get("mode","personal")
    if not re.fullmatch("[a-z0-9_]{1,15}",handle) or mode not in ("public","personal","csv"):
        raise ValueError("Archives require a valid handle and a daily report")
    if data.get("demo") or data.get("example"):
        raise ValueError("Save examples and demos to a standalone PNG")
    if "previous" in data:
        raise ValueError("Archives look up history automatically. Omit previous")
    root = Path(root).expanduser().resolve()
    root.mkdir(parents=True,exist_ok=True,mode=0o700)
    folder = root / handle / mode
    if folder.resolve()!=folder:
        raise ValueError("Symlinks are not allowed in the archive path")
    exported = mode == "csv"
    now = None if exported else timestamp(data)
    date_key = datetime.strptime(data["day"]["date"], "%Y-%m-%d").date().isoformat() if exported else now.date().isoformat()
    day = folder / date_key
    day.mkdir(parents=True, exist_ok=True)
    ignore = folder / ".gitignore"
    if not ignore.exists():
        with ignore.open("x") as f:
            f.write("*\n")
    if day.is_symlink():
        raise ValueError("The date directory cannot be a symlink")
    meta = folder / "style.json"
    avatar_cache = folder / "avatar.png"
    cache = folder.parent / "personal"
    if exported and cache.resolve() == cache:
        if not meta.exists():
            meta = cache / "style.json"
        if not avatar_cache.exists() and not avatar:
            avatar_cache = cache / "avatar.png"
    old = read(meta) if meta.is_file() else {}
    portrait = avatar or (avatar_cache if avatar_cache.exists() else None)
    theme = theme_id(data.get("theme"))
    if theme and theme not in THEMES:
        raise ValueError("Unknown theme")
    if avatar or old.get("edition") != 2 or theme or data.get("bio"):
        category = theme or (old.get("theme") if not data.get("bio") else None)
        style = identity(data.get("bio", ""), portrait, category)
    else:
        style = old
    for key in ("topics", "topics_en"):
        style[key] = data.get(key, old.get(key, ""))
    keys = ("name","name_en","lang","handle","as_of","approximate","followers","following")
    record = {k:data[k] for k in keys if k in data}
    record["day"] = {"date":date_key}
    if exported:
        record.update(day=data["day"], trend=data["trend"])
    elif mode == "public":
        record.update({k:data[k] for k in ("sample","pinned") if k in data})
    else:
        for key in ("verified", "verified_goal"):
            if key in data:
                record[key] = data[key]
        record["day"].update({k:data["day"][k] for k in DAY_FIELDS if k in data["day"]})
        if "rewards" in data:
            record["rewards"] = {k:data["rewards"][k] for k in ("verified_home_90d","target") if k in data["rewards"]}
    record.update(mode=mode,style=style,topics=style.get("topics",""),topics_en=style.get("topics_en",""))
    prior = [] if exported else [r for r in records(folder) if timestamp(r)<now and r.get('followers') is not None]
    if prior:
        last = sorted(prior,key=timestamp)[-1]
        record['previous'] = {k:last[k] for k in ("as_of","followers","following","verified","approximate") if k in last}
    image = render(record, portrait, font, style)
    with TemporaryDirectory(dir=day) as td:
        temp = Path(td)
        if avatar:
            photo(avatar).save(temp / "avatar.png")
            os.replace(temp / "avatar.png", avatar_cache)
        write(temp / "style.json", style)
        os.replace(temp / "style.json", folder / "style.json")
        write(temp / "snapshot.json", record)
        image.save(temp / "report.png")
        prefix = "export" if exported else now.strftime("%H%M%S")
        for version in range(1,10000):
            out = day / f"{prefix}-{version:04d}"
            if not out.exists():
                try:
                    temp.rename(out)
                    break
                except FileExistsError:
                    continue
        else:
            raise ValueError("Too many snapshots in one second")
    if not exported:
        daily(folder)
    return out / "report.png"
