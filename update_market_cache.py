#!/usr/bin/env python3
"""2Swing UNIFIED — final step: publish today's market_data.pkl as the
'market-cache' release asset (08 Sep 2026 speed fix #3).

The NEXT run then downloads this pkl and only fetches the missing recent days
(delta) instead of the full 5-year Yahoo history.

Loud and non-fatal: any failure here logs ⚠️ and exits 0 — the next run simply
does a full download. This step runs AFTER the merged publish, so a cache
problem can never delay or break the TV list.
"""
import json
import os
import sys
import urllib.error
import urllib.request

REPO = "n2muelm/2Swing"
TAG = "market-cache"
ASSET = "market_data.pkl"


def _req(token, method, url, body=None, ctype=None, raw_body=None):
    data = raw_body if raw_body is not None else (
        json.dumps(body).encode() if body is not None else None)
    r = urllib.request.Request(url, method=method, data=data)
    r.add_header("Authorization", f"Bearer {token}")
    r.add_header("Accept", "application/vnd.github+json")
    if body is not None:
        r.add_header("Content-Type", "application/json")
    if ctype:
        r.add_header("Content-Type", ctype)
    try:
        with urllib.request.urlopen(r, timeout=300) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def main() -> int:
    pkl = os.environ.get("MARKET_DATA_FILE", "market_data.pkl")
    token = os.environ.get("GH_TOKEN", "")
    if not token:
        print("⚠️ market-cache: no GH_TOKEN — skipping cache upload "
              "(next run will do a full 5-year download)")
        return 0
    if not os.path.exists(pkl):
        print("⚠️ market-cache: no market_data.pkl in workspace — skipping upload "
              "(next run will do a full 5-year download)")
        return 0

    blob = open(pkl, "rb").read()
    api = f"https://api.github.com/repos/{REPO}"

    st, body = _req(token, "GET", f"{api}/releases/tags/{TAG}")
    if st == 200:
        rel = json.loads(body)
        upload_url = rel["upload_url"].split("{")[0]
        for a in rel.get("assets", []):
            if a["name"] == ASSET:
                _req(token, "DELETE", f"{api}/releases/assets/{a['id']}")
                print(f"market-cache: removed old asset {a['id']}")
    else:
        st, body = _req(token, "POST", f"{api}/releases", {
            "tag_name": TAG,
            "target_commitish": "main",
            "name": "market-cache",
            "body": "Daily market_data.pkl for 2Swing incremental (delta) fetch — do not delete.",
            "draft": False,
            "prerelease": False,
        })
        if st not in (200, 201):
            print(f"⚠️ market-cache: release create failed HTTP {st}: {body[:200]} — "
                  f"next run will do a full 5-year download")
            return 0
        rel = json.loads(body)
        upload_url = rel["upload_url"].split("{")[0]
        print("market-cache: created release 'market-cache'")

    st, body = _req(token, "PUT", f"{upload_url}?name={ASSET}",
                    raw_body=blob, ctype="application/gzip")
    if st in (200, 201):
        meta = json.loads(body)
        print(f"💾 market-cache updated: asset {meta.get('id')} "
              f"({len(blob) / 1e6:.1f} MB) — next run does a fast delta fetch")
    else:
        print(f"⚠️ market-cache: asset upload failed HTTP {st}: {body[:200]} — "
              f"next run will do a full 5-year download")
    return 0


if __name__ == "__main__":
    sys.exit(main())
