#!/usr/bin/env python3
"""Met a jour config.json : 1er lien FMHY Streaming Sites, dernier scan One Piece VF, titres Geneve."""
import html
import json
import re
import sys
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CFG = ROOT / "config.json"
UA = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36",
    "Accept-Language": "fr-CH,fr;q=0.9,en;q=0.8",
}
FMHY_URL = "https://fmhy.net/video"
EXCLUDED_HOSTS = (
    "fmhy.net", "github.com", "discord.gg", "discord.com", "t.me", "twitter.com",
    "x.com", "reddit.com", "youtube.com", "paypal.me", "patreon.com", "ko-fi.com",
    "fmhy-grading.pages.dev", "rentry.co", "github.io",
)


def get(url, timeout=30):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", "replace")


def clean_text(fragment):
    txt = re.sub(r"<[^>]+>", " ", fragment)
    txt = html.unescape(txt)
    return re.sub(r"\s+", " ", txt).strip()


def fmhy_first_site():
    page = get(FMHY_URL)
    pos = page.find('id="streaming-sites"')
    if pos < 0:
        raise ValueError("section streaming-sites introuvable")
    start = page.rfind("<h2", 0, pos)
    if start < 0:
        start = pos
    end = page.find("<h2", start + 5)
    section = page[start:end] if end > 0 else page[start:start + 30000]
    for m in re.finditer(r'<a\b[^>]*href="([^"]+)"[^>]*>(.*?)</a>', section, flags=re.S | re.I):
        href = html.unescape(m.group(1)).strip()
        if not href.startswith(("http://", "https://")):
            continue
        host = urllib.parse.urlparse(href).netloc.lower()
        bare = host[4:] if host.startswith("www.") else host
        if any(bare == h or bare.endswith("." + h) for h in EXCLUDED_HOSTS):
            continue
        text = clean_text(m.group(2))
        if not text or not re.search(r"[A-Za-zÀ-ÿ]", text):
            continue
        name = re.split(r"\s*[\(\[]|\s+Mirrors?$", text)[0].strip(" /·-")[:40]
        if not name:
            continue
        return {"name": name, "url": href, "host": bare, "listed_on": "https://fmhy.net/video#streaming-sites"}
    raise ValueError("aucun site trouve dans la section streaming-sites")


def onepiece_from_opiecescans():
    page = get("https://opiecescans.com/")
    text = clean_text(page)
    m = re.search(r"Dernier scan One Piece VF\s*:\s*chapitre\s*(\d+)", text, flags=re.I)
    if not m:
        raise ValueError("dernier chapitre introuvable sur opiecescans")
    num = m.group(1)
    lm = re.search(r'href="(https?://[^"]*one-piece-scan-vf-chapter-' + re.escape(num) + r'/?[^"]*)"', page)
    url = html.unescape(lm.group(1)) if lm else f"https://opiecescans.com/manga/one-piece-scan-vf-chapter-{num}/"
    return {"chapter": num, "title": f"Chapitre {num}", "url": url, "source": "opiecescans.com"}


def onepiece_from_kpiece():
    page = get("https://www.kpiece.fr/")
    text = clean_text(page)
    m = re.search(r"Chapitre\s+(\d+)\s+est disponible en lecture VF", text, flags=re.I)
    if not m:
        raise ValueError("dernier chapitre introuvable sur kpiece")
    num = m.group(1)
    lm = re.search(r'href="(/scan/[^"]*/' + re.escape(num) + r'/1)"', page)
    if not lm:
        raise ValueError("lien du chapitre introuvable sur kpiece")
    return {"chapter": num, "title": f"Chapitre {num}", "url": "https://www.kpiece.fr" + html.unescape(lm.group(1)), "source": "kpiece.fr"}


def latest_onepiece_vf():
    errors = []
    for fn in (onepiece_from_opiecescans, onepiece_from_kpiece):
        try:
            return fn()
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{fn.__name__}: {exc}")
    raise ValueError("; ".join(errors))


def geneva_news(limit=5):
    entries = []
    seen = set()
    feeds = [
        ("TDG", "https://www.tdg.ch/regions/geneve/rss.html"),
        ("24 heures", "https://www.24heures.ch/regions/geneve/rss.html"),
    ]
    for source, url in feeds:
        try:
            root = ET.fromstring(get(url, timeout=20))
        except Exception as exc:  # noqa: BLE001
            print(f"feed {source} ignore: {exc}", file=sys.stderr)
            continue
        for item in root.findall(".//item"):
            title = clean_text(item.findtext("title") or "")
            link = (item.findtext("link") or "").strip()
            if not title or not link or title in seen:
                continue
            seen.add(title)
            entries.append({"source": source, "title": title, "url": link})
            if len(entries) >= limit:
                return entries
    return entries


def main():
    try:
        cfg = json.loads(CFG.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        cfg = {}

    cfg.setdefault("streaming", {
        "name": "FMHY Streaming",
        "url": "https://fmhy.net/video#streaming-sites",
        "host": "fmhy.net",
    })
    cfg.setdefault("onepiece", {
        "chapter": "1202",
        "title": "Chapitre 1202",
        "url": "https://opiecescans.com/manga/one-piece-scan-vf-chapter-1202/",
        "source": "opiecescans.com",
    })
    cfg.setdefault("reco", {
        "name": "JustWatch",
        "title": "Films & séries",
        "url": "https://www.justwatch.com/ch",
        "note": "Ou regarder en Suisse",
    })

    before = json.dumps({k: cfg.get(k) for k in ("streaming", "onepiece", "reco", "news")}, sort_keys=True, ensure_ascii=False)

    for key, fn in (
        ("streaming", fmhy_first_site),
        ("onepiece", latest_onepiece_vf),
        ("news", geneva_news),
    ):
        try:
            value = fn()
            if value:
                cfg[key] = value
                print(f"{key}: {json.dumps(value, ensure_ascii=False)[:220]}")
            else:
                print(f"{key}: vide, ancienne valeur conservee", file=sys.stderr)
        except Exception as exc:  # noqa: BLE001
            print(f"{key}: echec ({exc}), ancienne valeur conservee", file=sys.stderr)

    after = json.dumps({k: cfg.get(k) for k in ("streaming", "onepiece", "reco", "news")}, sort_keys=True, ensure_ascii=False)
    if after != before or "updated_at" not in cfg:
        cfg["updated_at"] = datetime.now(timezone(timedelta(hours=1))).isoformat(timespec="seconds")
    CFG.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("updated_at:", cfg.get("updated_at"))


if __name__ == "__main__":
    main()
