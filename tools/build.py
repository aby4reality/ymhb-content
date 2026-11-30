#!/usr/bin/env python3
"""
Build the hymn database the app downloads, from the hymn text files.

    python tools/build.py              # validate + build into ./site
    python tools/build.py --check      # validate only (used on pull requests)

Output (./site, published to GitHub Pages):
    manifest.json                      what the app reads first: version, file, checksum
    hymnal-<version>.db.gz             the database, gzip-compressed
    index.html                         a small human-readable status page

The content version is the time of the last commit, as YYYYMMDDHHMMSS (UTC), so it always
goes up and nobody has to bump it by hand. Override with CONTENT_VERSION=... if needed.
"""
import argparse
import datetime as dt
import gzip
import hashlib
import html
import json
import os
import re
import sqlite3
import subprocess
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hymnfile  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SCHEMA_VERSION = 1      # database layout; the app refuses a schema it doesn't know
MIN_APP_BUILD = 10      # oldest app build (ApplicationVersion) that can use this content

SCHEMA = """
CREATE TABLE Meta (Key TEXT PRIMARY KEY, Value TEXT NOT NULL);
CREATE TABLE Hymnal (
    Id INTEGER PRIMARY KEY, Code TEXT NOT NULL UNIQUE, Name TEXT NOT NULL,
    ShortName TEXT NOT NULL, LanguageCode TEXT NOT NULL, SortOrder INTEGER NOT NULL);
CREATE TABLE Category (
    Id INTEGER PRIMARY KEY, HymnalId INTEGER NOT NULL REFERENCES Hymnal(Id),
    Name TEXT NOT NULL, SortOrder INTEGER NOT NULL);
CREATE TABLE Hymn (
    Id INTEGER PRIMARY KEY, HymnalId INTEGER NOT NULL REFERENCES Hymnal(Id),
    Number INTEGER NOT NULL, FirstLine TEXT NOT NULL, CategoryId INTEGER REFERENCES Category(Id),
    Meter TEXT, BibleRef TEXT, EnglishRef TEXT, SearchText TEXT NOT NULL,
    UNIQUE (HymnalId, Number));
CREATE TABLE Verse (
    Id INTEGER PRIMARY KEY, HymnId INTEGER NOT NULL REFERENCES Hymn(Id),
    SortOrder INTEGER NOT NULL, Kind INTEGER NOT NULL, Number INTEGER, Text TEXT NOT NULL);
CREATE INDEX IX_Hymn_Category ON Hymn(CategoryId);
CREATE INDEX IX_Verse_Hymn ON Verse(HymnId, SortOrder);
"""


def fold(text):
    """Lower-case, strip tone marks/dots. MUST match YorubaText.Fold() in the app."""
    decomposed = unicodedata.normalize("NFD", text.lower())
    stripped = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    stripped = stripped.replace("─", " ").replace("'", "").replace("’", "")
    return " ".join(stripped.split())


def content_version():
    if os.environ.get("CONTENT_VERSION"):
        return int(os.environ["CONTENT_VERSION"])
    try:
        ts = int(subprocess.check_output(["git", "log", "-1", "--format=%ct"], cwd=ROOT, text=True).strip())
    except (subprocess.CalledProcessError, FileNotFoundError, ValueError):
        ts = int(dt.datetime.now(dt.timezone.utc).timestamp())
    return int(dt.datetime.fromtimestamp(ts, dt.timezone.utc).strftime("%Y%m%d%H%M%S"))


def load():
    """Read hymnals.json + every hymn file. Returns (books, errors, warnings)."""
    errors, warnings = [], []
    books = json.loads((ROOT / "hymnals.json").read_text(encoding="utf-8"))
    for book in books:
        book["categories"] = [hymnfile.nfc(c) for c in book.get("categories", [])]
        folder = ROOT / "hymns" / book["folder"]
        book["hymns"] = {}
        for path in sorted(folder.glob("*.txt")):
            rel = path.relative_to(ROOT).as_posix()
            if not re.fullmatch(r"\d+", path.stem):
                errors.append(f"{rel}: file name must be the hymn number, e.g. 012.txt")
                continue
            number = int(path.stem)
            if number in book["hymns"]:
                errors.append(f"{rel}: hymn {number} exists twice")
                continue
            try:
                hymn = hymnfile.parse(path.read_text(encoding="utf-8"), rel)
            except hymnfile.HymnFileError as e:
                errors.append(str(e))
                continue
            if hymn["category"] and hymn["category"] not in book["categories"]:
                errors.append(f"{rel}: category {hymn['category']!r} is not listed for {book['code']} in hymnals.json")
            stanzas = [v["number"] for v in hymn["verses"] if v["kind"] == "stanza"]
            if stanzas and sorted(set(stanzas)) != list(range(1, max(stanzas) + 1)):
                warnings.append(f"{rel}: stanza numbers {stanzas} are not 1, 2, 3 ...")
            elif len(stanzas) != len(set(stanzas)):
                warnings.append(f"{rel}: a stanza number appears twice {stanzas}")
            book["hymns"][number] = hymn
        if not book["hymns"]:
            errors.append(f"hymns/{book['folder']}: no hymn files")
        else:
            missing = sorted(set(range(1, max(book["hymns"]) + 1)) - set(book["hymns"]))
            if missing:
                warnings.append(f"{book['code']}: no file for hymn(s) {missing}")
    return books, errors, warnings


def build_db(books, path, version):
    if path.exists():
        path.unlink()
    db = sqlite3.connect(path)
    db.executescript(SCHEMA)
    db.executemany("INSERT INTO Meta VALUES (?, ?)", [
        ("SchemaVersion", str(SCHEMA_VERSION)),
        ("ContentVersion", str(version)),
        ("Source", "ymhb-content"),
    ])
    for sort, book in enumerate(books, 1):
        hid = db.execute(
            "INSERT INTO Hymnal (Code, Name, ShortName, LanguageCode, SortOrder) VALUES (?,?,?,?,?)",
            (book["code"], book["name"], book["shortName"], book["languageCode"], sort)).lastrowid
        cats = {}
        for csort, name in enumerate(book["categories"], 1):
            cats[name] = db.execute("INSERT INTO Category (HymnalId, Name, SortOrder) VALUES (?,?,?)",
                                    (hid, name, csort)).lastrowid
        for number in sorted(book["hymns"]):
            h = book["hymns"][number]
            search = fold(f"{number} {h['first_line']} " + " ".join(v["text"] for v in h["verses"]))
            hymn_id = db.execute(
                "INSERT INTO Hymn (HymnalId, Number, FirstLine, CategoryId, Meter, BibleRef, EnglishRef, SearchText) "
                "VALUES (?,?,?,?,?,?,?,?)",
                (hid, number, h["first_line"], cats.get(h["category"]), h["meter"], h["bible_ref"],
                 h["english_ref"], search)).lastrowid
            for vsort, v in enumerate(h["verses"], 1):
                db.execute("INSERT INTO Verse (HymnId, SortOrder, Kind, Number, Text) VALUES (?,?,?,?,?)",
                           (hymn_id, vsort, 0 if v["kind"] == "stanza" else 1, v["number"], v["text"]))
    db.commit()
    db.execute("VACUUM")
    db.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="validate only")
    ap.add_argument("--out", default=str(ROOT / "site"))
    args = ap.parse_args()

    books, errors, warnings = load()
    for w in warnings:
        print(f"warning: {w}")
    for e in errors:
        print(f"ERROR: {e}")
    total = sum(len(b["hymns"]) for b in books)
    print(f"{total} hymns in {len(books)} books, {len(errors)} error(s), {len(warnings)} warning(s)")
    if errors:
        sys.exit(1)
    if args.check:
        return

    version = content_version()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("hymnal-*.db.gz"):
        old.unlink()
    db_path = out / "hymnal.db"
    build_db(books, db_path, version)

    gz_name = f"hymnal-{version}.db.gz"
    raw = db_path.read_bytes()
    with gzip.GzipFile(out / gz_name, "wb", mtime=0) as f:
        f.write(raw)
    gz = (out / gz_name).read_bytes()
    manifest = {
        "format": 1,
        "schemaVersion": SCHEMA_VERSION,
        "contentVersion": version,
        "minAppBuild": MIN_APP_BUILD,
        "file": gz_name,
        "compression": "gzip",
        "sha256": hashlib.sha256(raw).hexdigest(),        # of the uncompressed database
        "size": len(raw),
        "downloadSize": len(gz),
        "hymns": total,
        "publishedAt": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    db_path.unlink()   # only the compressed copy is published

    books_html = "".join(f"<li>{html.escape(b['name'])}: {len(b['hymns'])} hymns</li>" for b in books)
    (out / "index.html").write_text(f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><meta name="robots" content="noindex">
<title>YMHB hymn content</title>
<style>body{{font:16px/1.6 system-ui,sans-serif;max-width:640px;margin:40px auto;padding:0 16px;color:#1f1a17;background:#fbf7f0}}
code{{background:#efe7da;padding:1px 5px;border-radius:4px}}h1{{color:#7a1f2b;font-size:24px}}</style></head><body>
<h1>YMHB hymn content</h1>
<p>Hymn data for the Yoruba Methodist Hymnal app. The app downloads updates from here automatically.</p>
<ul>{books_html}</ul>
<p>Content version <code>{version}</code>, published {manifest['publishedAt']}.<br>
Download size {len(gz) // 1024} KB · <a href="manifest.json">manifest.json</a></p>
</body></html>
""", encoding="utf-8")
    print(f"built content version {version}: {gz_name} ({len(gz) // 1024} KB, {len(raw) // 1024} KB unpacked)")


if __name__ == "__main__":
    main()
