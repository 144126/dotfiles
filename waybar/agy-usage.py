#!/usr/bin/env python3
import glob
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

API_URL = (
    "https://daily-cloudcode-pa.googleapis.com/v1internal:retrieveUserQuotaSummary"
)
UA = "antigravity/hub/2.31.0 linux/amd64"


def find_token_file():
    home = os.path.expanduser("~")
    candidates = glob.glob(
        os.path.join(
            home,
            ".t3/userdata/providers/antigravity/*/antigravity-acp/antigravity-oauth-token",
        )
    )
    candidates += glob.glob(
        os.path.join(home, ".gemini/antigravity-cli/antigravity-oauth-token")
    )
    candidates = [p for p in candidates if os.path.isfile(p)]
    if not candidates:
        return None
    return max(candidates, key=os.path.getmtime)


def read_access_token(token_path):
    with open(token_path) as f:
        data = json.load(f)
    tok = data.get("token")
    return tok.get("access_token") if isinstance(tok, dict) else tok


def refresh_access_token(token_path):
    acp_path = os.path.join(os.path.dirname(token_path), "acp_token.json")
    if not os.path.isfile(acp_path):
        return None
    with open(acp_path) as f:
        cfg = json.load(f)
    body = urllib.parse.urlencode(
        {
            "client_id": cfg["client_id"],
            "client_secret": cfg["client_secret"],
            "refresh_token": cfg["refresh_token"],
            "grant_type": "refresh_token",
        }
    ).encode()
    req = urllib.request.Request(
        cfg.get("token_uri", "https://oauth2.googleapis.com/token"),
        data=body,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=6) as r:
        return json.loads(r.read()).get("access_token")


def fetch_models(access_token):
    req = urllib.request.Request(
        API_URL,
        data=b"{}",
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
            "User-Agent": UA,
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=6) as r:
        return json.loads(r.read())


def fmt_reset(iso_ts):
    if not iso_ts:
        return ""
    try:
        dt = datetime.fromisoformat(iso_ts.replace("Z", "+00:00"))
        secs = max(0, int((dt - datetime.now(timezone.utc)).total_seconds()))
        h, rem = divmod(secs, 3600)
        m = rem // 60
        return f" (resets in {h}h {m:02d}m)" if h else f" (resets in {m}m)"
    except Exception:
        return ""


def short_reset(iso_ts):
    try:
        dt = datetime.fromisoformat(iso_ts.replace("Z", "+00:00"))
        secs = max(0, int((dt - datetime.now(timezone.utc)).total_seconds()))
        return f"{secs // 86400}d" if secs >= 86400 else f"{secs // 3600}h"
    except Exception:
        return ""


def emit(text, tooltip, cls):
    print(json.dumps({"text": text, "tooltip": tooltip, "class": cls}))


def main():
    token_path = find_token_file()
    if not token_path:
        emit("agy --", "Antigravity OAuth token not found", "err")
        return

    try:
        access = read_access_token(token_path)
        try:
            data = fetch_models(access)
        except urllib.error.HTTPError as e:
            if e.code == 401:
                access = refresh_access_token(token_path)
                if not access:
                    raise
                data = fetch_models(access)
            else:
                raise
    except Exception as e:
        emit("agy --", f"Antigravity quota error: {e}", "err")
        return

    pools = {}
    for grp in data.get("groups", []):
        name = (grp.get("displayName") or "").lower()
        for bucket in grp.get("buckets", []):
            bid = (bucket.get("bucketId") or "").lower()
            if bucket.get("window") != "weekly" and not bid.endswith("-weekly"):
                continue
            if "remainingFraction" not in bucket:
                continue
            if bid.startswith("gemini") or "gemini" in name:
                group = "Gemini"
            elif bid.startswith("3p") or "claude" in name:
                group = "Claude"
            else:
                continue
            rem = float(bucket["remainingFraction"])
            rst = bucket.get("resetTime") or ""
            if group not in pools or rem < pools[group][0]:
                pools[group] = (rem, rst)

    if not pools:
        emit("agy --", "No Antigravity weekly quota data", "err")
        return

    parts = []
    tips = ["Antigravity Weekly Quota"]
    min_pct = 100.0
    for key, short in (("Gemini", "G"), ("Claude", "C")):
        if key in pools:
            rem, rst = pools[key]
            pct = rem * 100.0
            min_pct = min(min_pct, pct)
            rst_short = short_reset(rst)
            parts.append(
                f"{short}:{round(pct)}%/{rst_short}"
                if rst_short
                else f"{short}:{round(pct)}%"
            )
            tips.append(f"{key} (weekly): {pct:.1f}% left{fmt_reset(rst)}")
    tips.append("Click to refresh")

    cls = "ok" if min_pct >= 50 else ("warn" if min_pct >= 20 else "crit")
    emit("agy " + " ".join(parts), "\n".join(tips), cls)


if __name__ == "__main__":
    main()
