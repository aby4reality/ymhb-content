"""
Read and write hymn text files.

A hymn file looks like this (hymns/ymhb/001.txt):

    First line: Mba le ni ẹgbẹrun ahọn
    Category: Isin
    Meter: C.M.
    Bible: Psa 100
    English: 1

    [1]
    Mba le ni ẹgbẹrun ahọn
    Ki nyin Olugbala, ...

    [Chorus]
    ...

    [2]
    ...

- The header is "Key: value" lines. Only "First line" is required.
- Each verse starts with a label line: [1], [2] ... for stanzas, [Chorus] for a chorus/refrain.
- A verse's text runs until the next label line. Blank lines inside a verse are kept;
  blank lines at its start and end are ignored.
- The hymn number comes from the file name, the hymn book from the folder.
"""
import re
import unicodedata

HEADER_KEYS = {
    "first line": "first_line",
    "category": "category",
    "meter": "meter",
    "bible": "bible_ref",
    "english": "english_ref",
}
HEADER_ORDER = [("First line", "first_line"), ("Category", "category"), ("Meter", "meter"),
                ("Bible", "bible_ref"), ("English", "english_ref")]
CHORUS_LABELS = {"chorus", "ègbe", "egbe", "refrain"}
LABEL_RE = re.compile(r"^\[\s*([^\]]+?)\s*\]\s*$")


class HymnFileError(ValueError):
    pass


def nfc(text):
    return unicodedata.normalize("NFC", text)


def parse(text, where="hymn"):
    """Parse a hymn file. Returns dict(first_line, category, meter, bible_ref, english_ref, verses)."""
    text = nfc(text.replace("\r\n", "\n").replace("\r", "\n")).lstrip("﻿")
    lines = text.split("\n")
    hymn = {key: None for _, key in HEADER_ORDER}
    hymn["verses"] = []

    i = 0
    # Header: until the first label line.
    while i < len(lines) and not LABEL_RE.match(lines[i]):
        line = lines[i].strip()
        i += 1
        if not line or line.startswith("#"):
            continue
        if ":" not in line:
            raise HymnFileError(f"{where}, line {i}: expected 'Key: value' or a verse label like [1], got: {line!r}")
        key, value = line.split(":", 1)
        field = HEADER_KEYS.get(key.strip().lower())
        if field is None:
            raise HymnFileError(f"{where}, line {i}: unknown header {key.strip()!r} "
                                f"(use: {', '.join(k for k, _ in HEADER_ORDER)})")
        hymn[field] = value.strip() or None

    if not hymn["first_line"]:
        raise HymnFileError(f"{where}: missing 'First line:' header")

    # Verses.
    current = None
    for n in range(i, len(lines)):
        m = LABEL_RE.match(lines[n])
        if m:
            label = m.group(1)
            if label.isdigit():
                current = {"kind": "stanza", "number": int(label), "lines": []}
            elif label.lower() in CHORUS_LABELS:
                current = {"kind": "chorus", "number": None, "lines": []}
            else:
                raise HymnFileError(f"{where}, line {n + 1}: unknown verse label [{label}] (use [1], [2] ... or [Chorus])")
            hymn["verses"].append(current)
        else:
            current["lines"].append(lines[n].rstrip())

    for v in hymn["verses"]:
        body = "\n".join(v.pop("lines")).strip("\n")
        if not body.strip():
            label = v["number"] if v["kind"] == "stanza" else "Chorus"
            raise HymnFileError(f"{where}: verse [{label}] is empty")
        v["text"] = body
    if not hymn["verses"]:
        raise HymnFileError(f"{where}: no verses (each verse starts with a label like [1])")
    return hymn


def dump(hymn):
    """Write a hymn dict back to file text (inverse of parse)."""
    out = []
    for label, key in HEADER_ORDER:
        if hymn.get(key):
            out.append(f"{label}: {hymn[key]}")
    for v in hymn["verses"]:
        out.append("")
        out.append(f"[{v['number']}]" if v["kind"] == "stanza" else "[Chorus]")
        out.append(v["text"])
    return "\n".join(out) + "\n"
