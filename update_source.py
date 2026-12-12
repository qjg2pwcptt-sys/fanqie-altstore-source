#!/usr/bin/env python3
"""抓取 GitHub Releases 最新版，重写 AltStore/LiveContainer 源 apps.json。"""

import json
import os
import plistlib
import re
import sys
import urllib.request
import zipfile
from io import BytesIO

TARGET_REPO = os.environ.get("TARGET_REPO", "POf-L/Fanqie-novel-Downloader")
SOURCE_PATH = os.environ.get("SOURCE_PATH", "apps.json")
MAX_VERSIONS = 5
TOKEN = os.environ.get("GITHUB_TOKEN")


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "altstore-source-bot"})
    if TOKEN:
        req.add_header("Authorization", f"Bearer {TOKEN}")
    with urllib.request.urlopen(req, timeout=120) as r:
        return r.read()


def load_release():
    path = os.environ.get("RELEASE_JSON")
    if path:
        return json.load(open(path, encoding="utf-8"))
    return json.loads(fetch(f"https://api.github.com/repos/{TARGET_REPO}/releases/latest"))


def load_ipa(url):
    path = os.environ.get("IPA_FILE")
    return open(path, "rb").read() if path else fetch(url)


def read_bundle_info(blob):
    with zipfile.ZipFile(BytesIO(blob)) as z:
        name = next(n for n in z.namelist()
                    if re.match(r"^Payload/[^/]+\.app/Info\.plist$", n))
        info = plistlib.loads(z.read(name))
    return {
        "bundle_id": info.get("CFBundleIdentifier"),
        "short_version": info.get("CFBundleShortVersionString"),
        "min_os": info.get("MinimumOSVersion") or "14.0",
    }


def main():
    release = load_release()
    tag = release["tag_name"]
    assets = release.get("assets", [])
    ipa = next((a for a in assets if a["name"].lower().endswith(".ipa")), None)
    if not ipa:
        sys.exit(f"发布 {tag} 中没有 .ipa 资源")

    data = json.load(open(SOURCE_PATH, encoding="utf-8"))
    app = data["apps"][0]

    ipa_blob = load_ipa(ipa["browser_download_url"])
    meta = read_bundle_info(ipa_blob)

    version = meta["short_version"] or tag.split("-")[-1]
    if any(v.get("version") == version for v in app["versions"]):
        print(f"已是最新版本 {version}，无需更新")
        return

    if meta["bundle_id"]:
        app["bundleIdentifier"] = meta["bundle_id"]

    new_entry = {
        "version": version,
        "date": release.get("published_at") or "",
        "downloadURL": ipa["browser_download_url"],
        "size": ipa["size"],
        "minOSVersion": meta["min_os"],
    }

    versions = [new_entry] + [v for v in app["versions"] if v.get("version") != version]
    app["versions"] = versions[:MAX_VERSIONS]
    data["apps"] = [app]

    with open(SOURCE_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print(f"已更新到 {version}（{ipa['size']} 字节，iOS {meta['min_os']}+）")


if __name__ == "__main__":
    main()
