# YMHB hymn content

The hymns used by the **Yoruba Methodist Hymnal (YMHB)** app: one text file per hymn.
When a change reaches the `main` branch, GitHub builds a new hymn database and publishes it to
<https://aby4reality.github.io/ymhb-content/>. Installed apps check that address when they open and
download the update in the background. No app release is needed for hymn corrections.

## Correcting a hymn

1. Open the hymn's file, e.g. [`hymns/ymhb/001.txt`](hymns/ymhb/001.txt) for YMHB 1, or `hymns/akokun/005.txt` for Akọkun 5.
2. Click the pencil icon (**Edit this file**), make the correction, and click **Commit changes**.
3. GitHub checks the file. If it finds a problem, the commit shows a red ✗ with the reason under **Actions**;
   fix it the same way. When it shows a green ✓, the update is live and apps pick it up the next time they open.

To review changes before they go live, commit to a new branch and open a pull request: the check runs
on the pull request, and nothing is published until it is merged into `main`.

## File format

```
First line: Mba le ni ẹgbẹrun ahọn
Category: Isin
Meter: C.M.
Bible: Psa 100
English: 1

[1]
Mba le ni ẹgbẹrun ahọn
Ki nyin Olugbala
...

[Chorus]
...

[2]
...
```

- **Header lines** at the top: `First line` (required, shown in lists), and optionally `Category`, `Meter`,
  `Bible` and `English` (the matching English hymn number).
- **`Category`** must be one of the topics listed for that book in [`hymnals.json`](hymnals.json),
  spelled exactly the same. To add a topic, add it there in the order it should appear in the index.
- **Verses** start with a label line on its own: `[1]`, `[2]` … for stanzas, `[Chorus]` for the chorus (Ègbe).
  Everything until the next label belongs to that verse.
- The hymn number is the file name (`012.txt` = hymn 12). To add a hymn, add a new file.
- Write Yoruba with its tone marks and dots (ẹ, ọ, ṣ, à, é …). Search in the app works with or without them.

## For developers

```
python tools/build.py --check   # validate all files
python tools/build.py           # build ./site (manifest.json + hymnal-<version>.db.gz)
```

- The content version is the time of the last commit (`YYYYMMDDHHMMSS`, UTC), so it always increases.
- `SCHEMA_VERSION` in `tools/build.py` must match what the app understands. Change it only together
  with an app release, and raise `MIN_APP_BUILD` to that release's build number.
- The search text is built by `fold()` in `tools/build.py`, which must stay identical to
  `YorubaText.Fold()` in the app.
