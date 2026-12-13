#!/usr/bin/env python3
"""GA5: extract +/-160 char snippets around ZZGA5 markers and classify raw vs escaped.

Usage: snippet.py <results_dir> <out_verdict_txt>
Classifies per input file (render/admin/export) whether each marker appears raw,
HTML-escaped (&lt;/&quot;/&#34; etc.), URL-encoded (%22/%3C), or absent.
Also decodes export.csv rows and reports the first character(s) of the formula cells.
"""
import csv, io, os, re, sys

root = sys.argv[1] if len(sys.argv) > 1 else "results"
out_path = sys.argv[2] if len(sys.argv) > 2 else os.path.join(root, "verdict.txt")

MARKERS = {
    "HTML": ["ZZGA5<b>M</b>", "ZZGA5&lt;b&gt;M&lt;/b&gt;", "ZZGA5&#60;b&#62;M&#60;/b&#62;"],
    "QUOTE": ['ZZGA5"data-x="1', "ZZGA5&quot;data-x=&quot;1", "ZZGA5%22data-x=%221", "ZZGA5&#34;data-x=&#34;1"],
    "FORMULA": ["=ZZGA5FORMULA", "'=ZZGA5FORMULA"],
    "FORMULA_SPACE": [" =ZZGA5FORMULA"],
}

def classify(text, forms):
    hits = [f for f in forms if f in text]
    return hits

lines = []
files = []
for name in sorted(os.listdir(root)):
    if name.startswith(("render", "admin-", "export", "db-verify", "subscribe-")) and \
       name.endswith((".txt", ".json", ".csv", ".html")):
        files.append(name)

for name in files:
    try:
        text = open(os.path.join(root, name), encoding="utf-8", errors="replace").read()
    except Exception as e:
        lines.append(f"FILE {name} unreadable {e}")
        continue
    lines.append(f"== FILE {name} bytes={len(text)}")
    for label, forms in MARKERS.items():
        hits = classify(text, forms)
        lines.append(f"  {label}: {'PRESENT ' + repr(hits) if hits else 'absent'}")
    # snippets around first occurrence of the stem (for human verdict)
    seen = 0
    for m in re.finditer(r"ZZGA5", text):
        if seen >= 3:
            lines.append("  ... (more ZZGA5 occurrences truncated)")
            break
        s = max(0, m.start() - 90); e = min(len(text), m.end() + 110)
        lines.append(f"  SNIP @{m.start()}: {text[s:e]!r}")
        seen += 1

# Export CSV cell analysis (raw bytes matter: BOM + guard prefix)
csv_path = os.path.join(root, "export.csv")
if os.path.exists(csv_path):
    raw = open(csv_path, "rb").read()
    lines.append(f"== EXPORT raw_first16_hex={raw[:16].hex()} bom={raw[:3] == bytes([0xEF,0xBB,0xBF])}")
    text = raw.decode("utf-8-sig", "replace")
    try:
        rows = list(csv.reader(io.StringIO(text)))
        for row in rows:
            for cell in row:
                if "ZZGA5FORMULA" in cell:
                    lines.append(f"  FORMULA_CELL repr={cell!r} first_char={cell[:1]!r} ords={[ord(c) for c in cell[:3]]}")
    except Exception as e:
        lines.append(f"  EXPORT parse error {e}")

verdict = "\n".join(lines) + "\n"
open(out_path, "w").write(verdict)
print(verdict[:6000])
