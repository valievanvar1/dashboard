"""Собирает свежие новости по темам из topics.json (Google News RSS) в news.json.

Запускается GitHub Action'ом каждое утро. Только стандартная библиотека Python.
"""
import json
import sys
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOCALES = {
    "es": ("es-419", "AR", "AR:es-419"),
    "ru": ("ru", "RU", "RU:ru"),
    "en": ("en-US", "US", "US:en"),
}
MAX_AGE_DAYS = 3


def build_url(query: str, lang: str) -> str:
    hl, gl, ceid = LOCALES.get(lang, LOCALES["es"])
    q = urllib.parse.quote(f"{query} when:{MAX_AGE_DAYS}d")
    return f"https://news.google.com/rss/search?q={q}&hl={hl}&gl={gl}&ceid={ceid}"


def parse_rss(xml_bytes: bytes, topic_id: str):
    root = ET.fromstring(xml_bytes)
    out = []
    for it in root.iter("item"):
        title = (it.findtext("title") or "").strip()
        link = (it.findtext("link") or "").strip()
        src_el = it.find("source")
        source = (src_el.text or "").strip() if src_el is not None and src_el.text else ""
        if source and title.endswith(" - " + source):
            title = title[: -len(" - " + source)]
        try:
            dt = parsedate_to_datetime(it.findtext("pubDate") or "")
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
        except (TypeError, ValueError):
            dt = datetime.now(timezone.utc)
        if title and link:
            out.append({"topic": topic_id, "title": title, "url": link, "source": source,
                        "date": dt.astimezone(timezone.utc).isoformat()})
    return out


def fetch(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (anvar-os dashboard)"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read()


def main() -> int:
    cfg = json.loads((ROOT / "topics.json").read_text(encoding="utf-8"))
    per_topic = int(cfg.get("per_topic", 8))
    cutoff = datetime.now(timezone.utc) - timedelta(days=MAX_AGE_DAYS)
    items, seen, ok = [], set(), 0
    for t in cfg["topics"]:
        try:
            got = parse_rss(fetch(build_url(t["query"], t.get("lang", "es"))), t["id"])
            ok += 1
        except Exception as e:  # одна тема не должна ронять остальные
            print(f"[warn] {t['id']}: {e}", file=sys.stderr)
            continue
        got = [g for g in got if datetime.fromisoformat(g["date"]) >= cutoff]
        got.sort(key=lambda g: g["date"], reverse=True)
        n = 0
        for g in got:
            key = g["title"].lower()[:90]
            if key in seen:
                continue
            seen.add(key)
            items.append(g)
            n += 1
            if n >= per_topic:
                break
        print(f"{t['id']}: {n}")
    if ok == 0:
        print("[error] ни одна тема не загрузилась, news.json не трогаю", file=sys.stderr)
        return 1
    items.sort(key=lambda g: g["date"], reverse=True)
    data = {
        "updated": datetime.now(timezone.utc).isoformat(),
        "topics": [{"id": t["id"], "name": t["name"]} for t in cfg["topics"]],
        "items": items,
    }
    (ROOT / "news.json").write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
