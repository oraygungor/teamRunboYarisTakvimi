"""Loss-resistant Team RunBo importer and race normalization (stdlib only)."""
from datetime import date, datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo
import argparse
import hashlib
import json
import re
import sys
import time
import unicodedata

URL = "https://teamrunbo.com/yaristakvimimiz/"
FILE = Path("races.json")
META = Path("calendar-meta.json")
TYPES = {"Yol": "🛣️", "Patika": "🌳", "Bisiklet": "🚴", "Yüzme": "🏊", "Oryantiring": "🧭", "Triatlon": "🏊", "HYROX": "🏋️", "Diğer": "🏁"}
TODAY = lambda: datetime.now(ZoneInfo("Europe/Istanbul")).date().isoformat()
def clean(value):
    return " ".join(str(value or "").split())

def norm(value):
    value = clean(value).casefold().replace("ı", "i")
    return re.sub(r"[^a-z0-9]+", " ", unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()).strip()

def safe_url(value):
    value = clean(value)
    try:
        u = urlsplit(value)
        return value if u.scheme in ("https", "http") and u.hostname and not u.username and not u.password else ""
    except ValueError:
        return ""

def iso(y, m, d):
    try:
        return date(int(y), int(m), int(d)).isoformat()
    except (ValueError, TypeError):
        return None

def parse_dates(raw):
    """Recognize exact dates/ranges, including cross-month and cross-year ranges.
    A month-only date is NOT silently converted to a day."""
    s = re.sub(r"\s+", "", clean(raw)).replace("–", "-").replace("—", "-")
    s = re.sub(r"TBC\.?$", "", s, flags=re.I)
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        try:
            return date.fromisoformat(s).isoformat(), date.fromisoformat(s).isoformat()
        except ValueError:
            return None, None
    match = re.fullmatch(r"(\d{1,2})(?:\.(\d{1,2})(?:\.(\d{4}))?)?-(\d{1,2})\.(\d{1,2})\.(\d{4})", s)
    if match:
        d1, m1, y1, d2, m2, y2 = match.groups()
        m1 = m1 or m2
        y1 = y1 or str(int(y2) - (int(m1) > int(m2)))
        a, b = iso(y1, m1, d1), iso(y2, m2, d2)
        return (a, b) if a and b and a <= b else (None, None)
    match = re.fullmatch(r"(\d{1,2})\.(\d{1,2})\.(\d{4})", s)
    if match:
        d, m, y = match.groups()
        a = iso(y, m, d)
        return a, a
    return None, None

def status_for(raw, notes="", struck=False):
    s = norm(raw + " " + notes)
    if "iptal" in s:
        return "cancelled"
    if re.search(r"\bertelen(?:di|en|mis)\b", s):
        return "postponed"
    if struck:
        return "cancelled_or_postponed"
    if "tbc" in norm(raw).split() or not parse_dates(raw)[0] or re.search(r"tarihi? (?:belli degil|konfirme degil)", s):
        return "tentative"
    return "listed"

def type_for(icon, name=""):
    s = norm(icon + " " + name)
    if "hyrox" in s: return "HYROX"
    if "triatlon" in s or "triathlon" in s or "ironman" in s or "aquathlon" in s: return "Triatlon"
    if any(x in icon for x in ("🌳", "🌋", "⛰", "🎢", "🌲")) or "patika" in s or "trail" in s: return "Patika"
    if "🛣" in icon or "yol" in norm(icon): return "Yol"
    if "🏊" in icon or "yuzme" in norm(icon): return "Yüzme"
    if any(x in icon for x in ("🚵", "🚴")) or "bisiklet" in norm(icon): return "Bisiklet"
    if "🧭" in icon or "oryantiring" in norm(icon): return "Oryantiring"
    return "Diğer"

def normalize(r):
    r = dict(r)
    for k in ("name", "date", "location", "distance", "notes", "icon"):
        r[k] = clean(r.get(k))
    r["link"] = safe_url(r.get("link"))
    a, b = parse_dates(r["date"])
    r["start_date"], r["end_date"] = a, b
    r["status"] = r.get("status") or status_for(r["date"], r["notes"])
    if not a and r["status"] in ("listed", "confirmed"): r["status"] = "tentative"
    r["type"] = r.get("type") if r.get("type") in TYPES else type_for(r["icon"], r["name"])
    if r["type"] == "Diğer" or "hyrox" in norm(r["name"]):
        r["type"] = type_for(r["icon"], r["name"])
    tags = [t for t in (r.get("tags") or []) if isinstance(t, str) and t != "TR"]
    notes = r["notes"]
    # Old scraper matched substrings like WMTRC as TR; only use an actual flag/token.
    if r.get("country") == "Türkiye" or "🇹🇷" in notes or re.search(r"(?<!\w)TR(?!\w)", notes):
        tags.insert(0, "TR")
        r["country"] = "Türkiye"
    else:
        r["country"] = clean(r.get("country")) or "Diğer"
    r["tags"] = list(dict.fromkeys(tags))
    r["sources"] = list(dict.fromkeys(u for u in (safe_url(v) for v in r.get("sources", [URL])) if u))
    r["source_kind"] = r.get("source_kind", "teamrunbo")
    if not r.get("id"):
        r["id"] = "race-" + hashlib.sha256("|".join(identity(r)).encode()).hexdigest()[:16]
    return r

def identity(r):
    return norm(r["name"]), r.get("start_date") or norm(r["date"]), norm(r["location"])

def load():
    data = json.loads(FILE.read_text(encoding="utf-8"))
    if not isinstance(data, list) or not data:
        raise ValueError("races.json boş veya geçersiz; mevcut dosya korunuyor")
    return [normalize(r) for r in data if clean(r.get("name")) and (clean(r.get("date")) or clean(r.get("location")))]

def protected(r):
    """Organiser/manual research outranks an unverified calendar import."""
    return r.get("source_kind") in {"web", "manual"} or bool(r.get("verified_at")) or r.get("status") == "confirmed"

def source_identities(r):
    # These are normalized name/date/location triples, not an edition-wide name lock.
    return {tuple(k) for k in r.get("source_identities", [])
            if isinstance(k, (list, tuple)) and len(k) == 3 and all(isinstance(v, str) for v in k)}

def remember_identities(r, *previous):
    keys = source_identities(r)
    for p in previous:
        keys.update(source_identities(p))
        keys.add(identity(p))
    keys.discard(identity(r))
    if keys:
        r["source_identities"] = [list(k) for k in sorted(keys)]
    else:
        r.pop("source_identities", None)

def assert_protected_unchanged(old, rows):
    """Fail closed before publication if any curated record was overwritten/lost."""
    by_id = {str(r["id"]): r for r in rows}
    metadata = {"sources", "source_identities"}
    for prev in old:
        if not protected(prev): continue
        row = by_id.get(str(prev["id"]))
        if row is None or any(row.get(k) != prev.get(k) for k in (set(row) | set(prev)) - metadata):
            raise ValueError(f"Web ile doğrulanan kayıt korunamadı: {prev['id']} / {prev['name']}. Yayın iptal edildi.")

def merge(old, incoming, researched=False):
    """Preserve curated editions; remember their original Team RunBo identities."""
    result = {identity(r): dict(r) for r in old}
    incoming = [normalize(r) for r in incoming]
    incoming_keys = {identity(r) for r in incoming}
    for r in incoming:
        key = identity(r)
        matches = [k for k, v in result.items() if researched and r.get("existing_id") is not None
                   and str(v["id"]) == str(r["existing_id"])]
        if len(matches) == 1:
            existing = result[matches[0]]
            if norm(existing["name"]) != norm(r["name"]):
                matches = []
        # Historical source identity is stronger than today's date/link. This also
        # covers a cleared date, spelling correction, and former TBC entry.
        if not matches and key not in result:
            aliases = [k for k,v in result.items() if key in source_identities(v)]
            if len(aliases) == 1:
                matches = aliases
            elif aliases and not researched:
                print(f"::warning::Belirsiz eski kaynak eşleşmesi, kayıt eklenmedi: {r['name']} {r['date']}")
                continue
        # Match the same edition conservatively when the source changes the spelling,
        # date or location. Do not merge two editions explicitly present in one import.
        if not matches and key not in result:
            near = []
            for k, v in result.items():
                if k in incoming_keys and k != key: continue
                vn = {norm(x).replace(" ", "") for x in [v["name"], *v.get("aliases", [])]}
                rn = {norm(x).replace(" ", "") for x in [r["name"], *r.get("aliases", [])]}
                same_name = bool(vn & rn)
                same_link = bool(v.get("link")) and v["link"].rstrip("/") == r.get("link","").rstrip("/")
                left, right = norm(v["location"]), norm(r["location"])
                same_place = bool(left and right) and (left in right or right in left)
                prior, current = v.get("start_date"), r.get("start_date")
                if not same_name: continue
                if current and current in v.get("previous_start_dates", []) and (same_place or same_link):
                    near.append(k)
                    continue
                if not prior or not current:
                    # Only merge unknown-date editions if the same year is explicit,
                    # and the name, place and/or site provide an edition hint.
                    y1 = re.search(r"20\d{2}", v["date"])
                    y2 = re.search(r"20\d{2}", r["date"])
                    if y1 and y2 and y1.group() == y2.group() and (same_link or (protected(v) and same_place)):
                        near.append(k)
                    continue
                gap = abs((date.fromisoformat(prior) - date.fromisoformat(current)).days)
                if (same_link and gap <= 60) or (same_place and gap == 0):
                    near.append(k)
            if len(near) == 1: matches = near
        previous_key = matches[0] if matches else key
        prev = result.get(previous_key)
        if prev and not researched and protected(prev):
            # Keep ALL curated fields, including TBC/cancellation, custom fields,
            # source priority, registration details and verification date.
            prev["sources"] = list(dict.fromkeys(prev["sources"] + r["sources"]))
            remember_identities(prev, r)
            continue
        if prev:
            r["id"] = prev["id"]
            remember_identities(r, prev)
            previous_dates = [*prev.get("previous_start_dates", []), *r.get("previous_start_dates", [])]
            if prev.get("start_date") and prev["start_date"] != r.get("start_date"):
                previous_dates.append(prev["start_date"])
            if previous_dates: r["previous_start_dates"] = list(dict.fromkeys(previous_dates))
            r["sources"] = list(dict.fromkeys(r["sources"] + prev["sources"]))
            r["tags"] = list(dict.fromkeys(r["tags"] + prev["tags"]))
            aliases = list(dict.fromkeys([*prev.get("aliases", []), *r.get("aliases", []), prev["name"], r["name"]]))
            if len(aliases) > 1: r["aliases"] = aliases
            if r.get("country") == "Diğer" and prev.get("country"): r["country"] = prev["country"]
            if not r["distance"]: r["distance"] = prev["distance"]
            if not r["notes"]: r["notes"] = prev["notes"]
            if not r["link"]: r["link"] = prev["link"]
            result.pop(previous_key, None)
        r.pop("existing_id", None)
        result[key] = r
    rows = sorted(result.values(), key=lambda r: (r.get("start_date") or "9999", norm(r["name"]), norm(r["location"])))
    ids = set()
    for r in rows:
        if str(r["id"]) in ids:
            r["id"] = "race-" + hashlib.sha256("|".join(identity(r)).encode()).hexdigest()[:20]
        ids.add(str(r["id"]))
    if not researched:
        assert_protected_unchanged(old, rows)
    return rows

class Tables(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables = []
        self.table = self.row = self.cell = None
    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "table" and self.table is None:
            self.table = {"id": attrs.get("id", ""), "rows": []}
        elif tag == "tr" and self.table is not None:
            self.row = []
        elif tag in ("td", "th") and self.row is not None:
            self.cell = {"text": "", "links": [], "struck": False, "header": tag == "th"}
        elif self.cell is not None:
            if tag == "a" and attrs.get("href"):
                self.cell["links"].append(attrs["href"])
            if tag in ("del", "s", "strike") or "line-through" in attrs.get("style", ""):
                self.cell["struck"] = True
            if tag in ("br", "p", "div"):
                self.cell["text"] += " "
    def handle_data(self, data):
        if self.cell is not None:
            self.cell["text"] += data
    def handle_endtag(self, tag):
        if tag in ("td", "th") and self.cell is not None and self.row is not None:
            self.cell["text"] = clean(self.cell["text"])
            self.row.append(self.cell)
            self.cell = None
        elif tag == "tr" and self.row is not None and self.table is not None:
            self.table["rows"].append(self.row)
            self.row = None
        elif tag == "table" and self.table is not None:
            self.tables.append(self.table)
            self.table = self.row = self.cell = None

def parse_html(html):
    parser = Tables()
    parser.feed(html)
    rows = []
    for table in parser.tables:
        sample = table["rows"][:8]
        headers = " ".join(norm(c["text"]) for row in sample for c in row if c["header"] or row is sample[0])
        if "yaris adi" not in headers or "tarih" not in headers:
            if table["id"] != "tablepress-1":
                continue
        for row in table["rows"]:
            if len(row) < 6 or any(c["header"] for c in row[:6]):
                continue
            icon, name, raw, location, distance, notes = [c["text"] for c in row[:6]]
            if not name or not location or not raw or norm(name) == "yaris adi":
                continue
            if not parse_dates(raw)[0] and not re.search(r"\b(?:tbc|belli degil|konfirme|planlaniyor)\b", norm(raw)):
                continue
            tags = [t for t in ("UTMB", "ITRA", "YENİ") if t in notes]
            links = [safe_url(urljoin(URL, x)) for x in row[1]["links"] if not x.startswith("#")]
            rows.append(normalize({"name": name, "date": raw, "location": location, "distance": distance,
                       "notes": notes, "icon": icon, "type": type_for(icon, name), "link": next((u for u in links if u), ""),
                       "tags": tags, "status": status_for(raw, notes, any(c["struck"] for c in row[:4])),
                       "sources": [URL], "source_kind": "teamrunbo"}))
    if len(rows) < 20:
        raise ValueError(f"Takvim tablosu bulunamadı veya beklenmedik derecede az satır: {len(rows)}. Dosya değiştirilmiyor.")
    return rows

def scrape():
    for attempt in range(3):
        try:
            request = Request(URL, headers={"User-Agent": "Mozilla/5.0 (compatible; TeamRunBoCalendar/2.0)", "Accept": "text/html"})
            with urlopen(request, timeout=40) as response:
                html = response.read(12_000_000).decode("utf-8", errors="replace")
            return parse_html(html)
        except Exception as exc:
            print(f"Scrape denemesi {attempt+1}/3: {type(exc).__name__}: {exc}", file=sys.stderr)
            if attempt < 2: time.sleep(2 ** attempt)
    raise RuntimeError("Team RunBo kaynağı okunamadı; mevcut takvim korunuyor.")

def write(rows, method, details):
    if not rows or len({str(r["id"]) for r in rows}) != len(rows):
        raise ValueError("Geçersiz veri; kayıt iptal edildi")
    for path, data in [(FILE, rows), (META, {"updated_at": datetime.now(timezone.utc).isoformat(), "method": method,
                                                       "records": len(rows), **details})]:
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        tmp.replace(path)
    print(f"{method}: {len(rows)} kayıt. {details}")
    import os
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(f"### Yarış takvimi · {method}\n\nToplam: {len(rows)}\n\n" + "\n".join(f"- {k}: {v}" for k, v in details.items()) + "\n")

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--normalize", action="store_true", help="Yalnız eski kayıtları normalize eder; internet kullanmaz")
    args = parser.parse_args()
    old = load()
    new = [] if args.normalize else scrape()
    rows = merge(old, new)
    write(rows, "normalization" if args.normalize else "teamrunbo", {"previous": len(old), "source_rows": len(new)})

if __name__ == "__main__":
    main()

