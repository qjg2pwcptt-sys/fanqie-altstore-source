#!/usr/bin/env python3
"""抓取 GitHub Releases 最新版，重写 AltStore/LiveContainer 源 apps.json。

版本号规则：CFBundleShortVersionString + 构建号，例如 2026.12.13.807。
作者经常一天内多次发版但软件版本号不变（只有构建号从 351 变到 807），
只按版本号去重会把同一天的新构建漏掉，所以这里用「版本号+构建号」判定。
"""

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
MIRROR_PREFIX = os.environ.get("MIRROR_PREFIX", "https://gh-proxy.com/")
MIRROR_PATH = os.environ.get("MIRROR_PATH", "apps-mirror.json")
MAX_VERSIONS = 5
TOKEN = os.environ.get("GITHUB_TOKEN")


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "altstore-source-bot"})
    if TOKEN:
        req.add_header("Authorization", f"Bearer {TOKEN}")
    with urllib.request.urlopen(req, timeout=180) as r:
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
        "build": str(info.get("CFBundleVersion") or ""),
        "min_os": info.get("MinimumOSVersion") or "14.0",
    }


def parse_tag(tag):
    """unsigned-v2026.12.13-807-r919 -> ('2026.12.13', '807')"""
    m = re.search(r"v?(\d{4}\.\d{1,2}\.\d{1,2})-(\d+)-r\d+$", tag)
    if m:
        return m.group(1), m.group(2)
    return None, None


def same_day(entry_version, short):
    return entry_version == short or entry_version.startswith(short + ".")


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

    tag_ver, tag_build = parse_tag(tag)
    short = meta["short_version"] or tag_ver or tag
    # CFBundleVersion 与短版本号相同（都是 2026.12.13），构建号只能从 tag 里取
    build = tag_build or ""
    version = f"{short}.{build}" if build else short

    exists = any(v.get("version") == version or v.get("downloadURL") == ipa["browser_download_url"]
                 for v in app["versions"])
    if exists:
        write_outputs(data)
        print(f"已是最新版本 {version}（{tag}），无需更新")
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

    # 同一天的同版本旧构建被新构建取代，避免源里出现两条 2026.12.13.x
    kept = [v for v in app["versions"] if not same_day(v.get("version", ""), short)]
    app["versions"] = ([new_entry] + kept)[:MAX_VERSIONS]
    data["apps"] = [app]

    write_outputs(data)
    print(f"已更新到 {version}（{tag}，{ipa['size']} 字节，iOS {meta['min_os']}+）")


def write_outputs(data):
    """同时写原始源和镜像源（镜像源的 downloadURL 加国内加速前缀）。"""
    _dump(data, SOURCE_PATH)

    if not MIRROR_PREFIX:
        return
    mirror = json.loads(json.dumps(data))
    for v in mirror["apps"][0]["versions"]:
        url = v.get("downloadURL", "")
        if url.startswith("http") and not url.startswith(MIRROR_PREFIX):
            v["downloadURL"] = MIRROR_PREFIX + url
    _dump(mirror, MIRROR_PATH)


def _dump(obj, path):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
        f.write("\n")


if __name__ == "__main__":
    main()
