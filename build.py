#!/usr/bin/env python3
"""
GitHub Pages / Netlify にそのまま置ける静的サイトを dist/ に書き出す。

  python3 build.py            data.json をそのまま使ってビルド
  python3 build.py --scrape   先に scrape.py を走らせてからビルド

やっていること:
  - data.json を HTML に埋め込む(配信直前の fetch を無くし、file:// でも開けるようにする)
  - style.css / app.js に内容ハッシュを付けてキャッシュを破棄させる
  - GitHub Pages 用に .nojekyll を置く
"""

import hashlib
import json
import shutil
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).parent
DIST = ROOT / "dist"
JST = timezone(timedelta(hours=9))

ASSETS = ["style.css", "app.js"]


def digest(text):
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:8]


def main():
    if "--scrape" in sys.argv:
        args = [a for a in sys.argv[1:] if a != "--scrape"]
        print("[build] scrape.py を実行します …")
        rc = subprocess.call([sys.executable, str(ROOT / "scrape.py"), *args])
        if rc != 0:
            print("[build] scrape.py が失敗しました", file=sys.stderr)
            return rc

    data_path = ROOT / "data.json"
    if not data_path.exists():
        print("[build] data.json がありません。先に python3 scrape.py を実行してください。",
              file=sys.stderr)
        return 1

    raw = data_path.read_text(encoding="utf-8")
    data = json.loads(raw)

    if DIST.exists():
        shutil.rmtree(DIST)
    DIST.mkdir(parents=True)

    html = (ROOT / "index.html").read_text(encoding="utf-8")

    # アセットにハッシュを付ける
    for name in ASSETS:
        body = (ROOT / name).read_text(encoding="utf-8")
        (DIST / name).write_text(body, encoding="utf-8")
        html = html.replace(f'"{name}"', f'"{name}?v={digest(body)}"')

    # data.json を埋め込む。JSON 中の "</" だけ壊れないように逃がす。
    inline = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    html = html.replace(
        "<script src=",
        f'<script type="application/json" id="bootstrap-data">{inline}</script>\n<script src=',
        1,
    )

    (DIST / "index.html").write_text(html, encoding="utf-8")
    # 埋め込み済みだが、確認・再利用しやすいように生データも置いておく
    (DIST / "data.json").write_text(raw, encoding="utf-8")
    # GitHub Pages の Jekyll 処理を止める
    (DIST / ".nojekyll").write_text("", encoding="utf-8")

    built = datetime.now(JST).strftime("%Y-%m-%d %H:%M JST")
    total = sum(f.stat().st_size for f in DIST.rglob("*") if f.is_file())
    upcoming = sum(
        1 for e in data["events"]
        if any((s.get("end") or s["date"]) >= datetime.now(JST).strftime("%Y-%m-%d")
               for s in e["schedule"])
    )
    conflicts = sum(len(e.get("conflicts", [])) for e in data["events"])

    print(f"\n=> {DIST}/ にビルドしました ({built})")
    print(f"   部門 {len(data['teams'])} / 大会 {len(data['events'])}"
          f"（開催予定・開催中 {upcoming}）/ Liquipedia との相違 {conflicts}件")
    print(f"   合計 {total / 1024:.0f} KB")
    for f in sorted(DIST.rglob("*")):
        if f.is_file():
            print(f"     {f.relative_to(DIST)}  {f.stat().st_size / 1024:.1f} KB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
