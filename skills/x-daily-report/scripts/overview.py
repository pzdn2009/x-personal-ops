"""Read a daily X account overview export without accessing the network."""
import csv
import re
from datetime import date, datetime, timedelta

from style import ZH

FIELDS = {
    "date": "date", "impressions": "impressions", "new follows": "follows",
    "unfollows": "unfollows", "profile visits": "profile_visits",
    "engagements": "engagements", "likes": "likes", "replies": "replies_received",
    "reposts": "reposts", "create post": "posts", "posts": "posts",
    "handle": "handle", "username": "handle", **ZH["csv_headers"],
}


def parse_date(text):
    for fmt in ("%Y-%m-%d", "%a, %b %d, %Y", "%b %d, %Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            pass
    raise ValueError("Unsupported date. Use YYYY-MM-DD or the X account overview date")


def overview(path, handle=None, selected=None):
    rows, handles = {}, set()
    if handle:
        handles.add(handle.lstrip("@").lower())
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        fields = [FIELDS.get(k.strip().lower().replace("_", " ")) for k in next(reader, [])]
        known = [k for k in fields if k]
        if not {"date", "impressions"} <= set(known) or len(known) != len(set(known)):
            raise ValueError("Use an account overview CSV with unique Date and Impressions columns")
        for cells in reader:
            if not any(v.strip() for v in cells):
                continue
            if len(cells) != len(fields):
                raise ValueError(f"Wrong number of columns on CSV line {reader.line_num}")
            row = {k: v.strip() for k, v in zip(fields, cells) if k and v.strip()}
            when = parse_date(row.pop("date", ""))
            if when in rows:
                raise ValueError(f"Multiple rows for {when}. Use a daily account overview")
            if "handle" in row:
                handles.add(row.pop("handle").lstrip("@").lower())
            for key, raw in row.items():
                if not re.fullmatch(r"[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+", raw):
                    raise ValueError(f"Invalid {key} on CSV line {reader.line_num}")
                row[key] = int(raw.replace(",", ""))
            if row.get("impressions") and "engagements" in row:
                row["engagement_rate_pct"] = round(100 * row["engagements"] / row["impressions"], 2)
            rows[when] = row
    if not rows:
        raise ValueError("No daily records in CSV")
    if len(handles) != 1:
        raise ValueError("Confirm one matching X account with --handle")
    target = date.fromisoformat(selected) if selected else max(rows)
    if target not in rows or rows[target].get("impressions") is None:
        raise ValueError(f"No impressions for {target}. Choose a date in the CSV")
    start = max(min(rows), target - timedelta(days=6))
    trend = {}
    for i in range((target - start).days + 1):
        day = start + timedelta(days=i)
        trend[day.isoformat()] = rows.get(day, {}).get("impressions")
    return dict(mode="csv", handle=handle or handles.pop(),
                day=dict(rows[target], date=target.isoformat()), trend=trend)
