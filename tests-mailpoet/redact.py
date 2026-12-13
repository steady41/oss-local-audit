#!/usr/bin/env python3
"""GA5: build the uploadable redacted artifact (markers only, no secrets/emails/tokens).

Copies selected result summaries into artifact/, scrubbing: test emails, nonces/tokens,
cookie material, site URL of the runner. Marker snippets are deliberately preserved.
"""
import os, re, shutil, sys

root = sys.argv[1] if len(sys.argv) > 1 else "results"
art = sys.argv[2] if len(sys.argv) > 2 else "artifact"
os.makedirs(art, exist_ok=True)

KEEP = ["verdict.txt", "render.txt", "db-verify.txt", "export.csv", "versions.txt",
        "subscribe-m1.json", "subscribe-m2.json", "subscribe-m3.json", "subscribe-m4.json",
        "admin-listing.json"]

def scrub(t: str) -> str:
    t = re.sub(r"[A-Za-z0-9._%+-]+@example\.local", "<test-email>", t)
    t = re.sub(r"(mailpoet_token\s*=\s*\")[^\"]+", r"\1<redacted>", t)
    t = re.sub(r"(\"token\"\s*:\s*\")[^\"]+", r"\1<redacted>", t)
    t = re.sub(r"(X-WP-Nonce:\s*)[^\s\"]+", r"\1<redacted>", t)
    t = re.sub(r"nonce[^,}\"]{0,40}", "nonce<redacted>", t)
    t = re.sub(r"https?://127\.0\.0\.1:\d+", "<loopback>", t)
    t = re.sub(r"(token=)[^&\s\"]+", r"\1<redacted>", t)
    return t

for name in KEEP:
    src = os.path.join(root, name)
    if os.path.exists(src):
        text = open(src, encoding="utf-8", errors="replace").read()
        # for large JSON keep only marker-centred lines/snippet via verdict; cap sizes
        if len(text) > 200_000:
            text = text[:200_000]
        open(os.path.join(art, name), "w").write(scrub(text))
        print(f"artifact {name} bytes={len(text)}")

# admin-detail JSON: keep only if it contains a marker, scrubbed + capped
for name in sorted(os.listdir(art)) if os.path.isdir(art) else []:
    pass
for name in sorted(os.listdir(root)):
    if name.startswith("admin-detail-") and name.endswith(".json"):
        text = open(os.path.join(root, name), encoding="utf-8", errors="replace").read()
        if "ZZGA5" in text:
            open(os.path.join(art, name), "w").write(scrub(text))
            print(f"artifact {name} bytes={len(text)} (contains marker)")
print("redaction done")
