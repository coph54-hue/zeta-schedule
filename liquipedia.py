#!/usr/bin/env python3
"""
Liquipedia から ZETA DIVISION の試合予定を取得する。

各 wiki の "ZETA DIVISION" チームページに含まれる
  - Upcoming Matches (開始日時が Unix タイムスタンプで入っている)
  - 出場予定/開催中の大会一覧 (会期つき)
を抜き出して liquipedia.json に保存する。

Liquipedia の API 利用規約に合わせて
  - 用途と連絡先を含む User-Agent を送る
  - action=parse は 30 秒に 1 回、それ以外は 2 秒に 1 回まで
  - 取得結果は .cache/ に保存し、既定 6 時間は再取得しない
を守る。
"""

import gzip
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from html import unescape
from pathlib import Path

CACHE = Path(__file__).with_name(".cache")
OUT = Path(__file__).with_name("liquipedia.json")
JST = timezone(timedelta(hours=9))

# Liquipedia は User-Agent に用途と連絡先を入れることを求めている。
# 公開リポジトリにメールアドレスを載せずに済むよう、環境変数で差し替えられるようにする。
CONTACT = os.environ.get("LIQUIPEDIA_CONTACT", "https://github.com/ (repository issues)")
USER_AGENT = (f"ZetaDivisionScheduleApp/1.0 "
              f"(personal, non-commercial schedule viewer; contact: {CONTACT})")

PARSE_INTERVAL = 30.0    # action=parse の最小間隔(秒)
QUERY_INTERVAL = 2.0     # その他の action の最小間隔(秒)
CACHE_TTL = 6 * 3600

# wiki -> ZETA DIVISION 側の部門名
WIKIS = {
    "valorant": "VALORANT",
    "overwatch": "OVERWATCH",
    "apexlegends": "APEX LEGENDS",
    "pokemon": "POKÉMON UNITE",
    "brawlstars": "BRAWL STARS",
    "fortnite": "FORTNITE",
    "teamfighttactics": "TEAMFIGHT TACTICS",
    "identityv": "IDENTITY V",
}

TEAM_PAGE = "ZETA DIVISION"

MONTHS = {m: i + 1 for i, m in enumerate(
    ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"])}

_last = {"parse": 0.0, "other": 0.0}


# ---------------------------------------------------------------- http

def _throttle(action):
    key = "parse" if action == "parse" else "other"
    gap = PARSE_INTERVAL if key == "parse" else QUERY_INTERVAL
    wait = _last[key] + gap - time.monotonic()
    if wait > 0:
        time.sleep(wait)
    _last[key] = time.monotonic()


def api(wiki, params, ttl=CACHE_TTL):
    """Liquipedia API を叩く。キャッシュが新しければそれを返す。"""
    CACHE.mkdir(exist_ok=True)
    key = re.sub(r"[^\w.-]", "_", f"{wiki}-{params.get('action')}-{params.get('page', '')}")
    path = CACHE / f"{key}.json"
    if path.exists() and time.time() - path.stat().st_mtime < ttl:
        return json.loads(path.read_text(encoding="utf-8"))

    _throttle(params.get("action"))
    url = f"https://liquipedia.net/{wiki}/api.php?" + urllib.parse.urlencode(
        {**params, "format": "json"})
    req = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT,
        "Accept-Encoding": "gzip",
    })
    with urllib.request.urlopen(req, timeout=60) as r:
        raw = r.read()
        if r.headers.get("Content-Encoding") == "gzip":
            raw = gzip.decompress(raw)
    data = json.loads(raw)
    path.write_text(json.dumps(data), encoding="utf-8")
    return data


def page_html(wiki, page, ttl=CACHE_TTL):
    try:
        d = api(wiki, {"action": "parse", "page": page, "prop": "text"}, ttl)
        return d["parse"]["text"]["*"]
    except Exception as e:                                      # noqa: BLE001
        print(f"  ! {wiki}/{page}: {e}", file=sys.stderr)
        return ""


# ---------------------------------------------------------------- parsing

def text_of(html):
    return re.sub(r"\s+", " ", unescape(re.sub("<[^>]+>", " ", html))).strip()


def _section(html, heading_id):
    """<h2 id="..."> 以降、次の h2 までを切り出す。"""
    m = re.search(rf'<h2 id="{heading_id}"', html)
    if not m:
        return ""
    rest = html[m.end():]
    nxt = re.search(r'<h2 id="', rest)
    return rest[: nxt.start()] if nxt else rest


STREAM_PLATFORM = {
    "twitch": ("https://www.twitch.tv/{}", "Twitch"),
    "youtube": ("https://www.youtube.com/@{}", "YouTube"),
    "afreeca": ("https://play.sooplive.co.kr/{}", "SOOP"),
    "soop": ("https://play.sooplive.co.kr/{}", "SOOP"),
    "kick": ("https://kick.com/{}", "Kick"),
    "huya": ("https://www.huya.com/{}", "HUYA"),
    "bilibili": ("https://live.bilibili.com/{}", "bilibili"),
    "trovo": ("https://trovo.live/s/{}", "Trovo"),
}


def normalize_stream(href):
    """
    Liquipedia の配信ボタンは /wiki/Special:Stream/twitch/Name という中継ページを指すので、
    可能なら配信プラットフォームの直リンクに変換する。
    """
    m = re.search(r"Special:Stream/([^/]+)/(.+)$", href)
    if m:
        platform, channel = m.group(1).lower(), urllib.parse.unquote(m.group(2))
        tmpl, label = STREAM_PLATFORM.get(platform, (None, platform))
        if tmpl:
            return {"url": tmpl.format(channel.replace(" ", "_")), "label": label}
    if href.startswith("/"):
        href = "https://liquipedia.net" + href
    return {"url": href, "label": "配信"}


def extract_matches(html, wiki):
    """Upcoming Matches の各カードから日時・大会・対戦相手・配信を取り出す。"""
    section = _section(html, "Upcoming_Matches")
    if not section:
        return []

    out = []
    items = re.findall(
        r'<div class="carousel-item".*?(?=<div class="carousel-item"|<div class="carousel-fade|\Z)',
        section, re.S)
    for it in items:
        ts = re.search(r'data-timestamp="(\d+)"', it)
        if not ts:
            continue
        when = datetime.fromtimestamp(int(ts.group(1)), JST)

        tn = re.search(r'match-info-tournament-name">(.*?)</span>\s*</span>', it, re.S) or \
             re.search(r'match-info-tournament-name">(.*?)</span>', it, re.S)
        tour = text_of(tn.group(1)) if tn else ""
        href = re.search(r'match-info-tournament-name">.*?<a href="([^"]+)"', it, re.S)
        tour_url = "https://liquipedia.net" + href.group(1) if href else None

        # 対戦相手: 自チーム(selflink)以外の opponent ブロック
        opponents = []
        for blk in re.findall(r'match-info-opponent-identity">(.*?)</div>\s*</div>', it, re.S):
            if "mw-selflink" in blk:
                continue
            a = re.search(r'<a href="[^"]*"\s+title="([^"]+)"', blk)
            name = a.group(1) if a else text_of(blk)
            if name and name != TEAM_PAGE:
                opponents.append(name)
        opponent = opponents[0] if opponents else None

        streams = []
        sb = re.search(r'match-info-stream-buttons">(.*?)</div>', it, re.S)
        if sb:
            for u in re.findall(r'href="([^"]+)"', sb.group(1)):
                streams.append(normalize_stream(u))

        out.append({
            "wiki": wiki,
            "timestamp": int(ts.group(1)),
            "date": when.strftime("%Y-%m-%d"),
            "time": when.strftime("%H:%M"),
            "tournament": tour,
            "tournament_url": tour_url,
            "opponent": opponent,
            "streams": streams,
        })
    out.sort(key=lambda m: m["timestamp"])
    return out


def parse_place(text):
    """"1st" / "3rd" / "5th - 8th" / "9th-16th" を (数値, 表示用文字列) に直す。"""
    nums = re.findall(r"(\d+)\s*(?:st|nd|rd|th)", text or "", re.I)
    if not nums:
        return None, (text or "").strip() or None
    if len(nums) >= 2 and nums[0] != nums[1]:
        return int(nums[0]), f"{nums[0]}〜{nums[1]}位"
    return int(nums[0]), f"{nums[0]}位"


def extract_achievements(html, wiki):
    """Results > Achievements テーブルから大会ごとの順位を取り出す。"""
    section = _section(html, "Results")
    if not section:
        return []
    section = section.replace("&#95;&#95;", "__")

    out = []
    for row in re.findall(r'<tr class="table2__row--body.*?</tr>', section, re.S):
        date = re.search(r">(\d{4}-\d{2}-\d{2})<", row)
        if not date:
            continue
        # 順位セル(placement-box を含む td)を特定する
        cell = re.search(r"<td[^>]*>(?:(?!</td>).)*?placement-box.*?</td>", row, re.S)
        if not cell:
            continue
        sort_val = re.search(r'data-sort-value="(\d+)"', cell.group(0))
        ptext = re.search(r'placement-text">(.*?)</span>', cell.group(0), re.S)
        place, place_text = parse_place(text_of(ptext.group(1)) if ptext else "")
        if place is None and sort_val:
            place, place_text = int(sort_val.group(1)), f"{sort_val.group(1)}位"
        if place is None:
            continue

        tours = re.findall(r'<td[^>]*data-sort-value="([^"]+)">\s*<a href="([^"]+)"', row)
        name = url = None
        if tours:
            name, href = tours[-1]
            url = "https://liquipedia.net" + href

        out.append({
            "wiki": wiki,
            "date": date.group(1),
            "place": place,
            "place_text": place_text,
            "tournament": unescape(name) if name else None,
            "url": url,
        })
    return out


def _range_dates(text, today):
    """"Jul 16 – Sep 06" のような会期表記を ISO 日付に直す(年は今日から推定)。"""
    parts = re.findall(r"([A-Z][a-z]{2})\s+(\d{1,2})(?:,\s*(\d{4}))?", text)
    if not parts:
        return None, None
    def build(p, base_year):
        mon, day, yr = p
        if mon not in MONTHS:
            return None
        year = int(yr) if yr else base_year
        try:
            return datetime(year, MONTHS[mon], int(day)).date()
        except ValueError:
            return None
    start = build(parts[0], today.year)
    if start and not parts[0][2] and (start - today).days < -200:
        start = build(parts[0], today.year + 1)
    end = build(parts[-1], start.year if start else today.year) if len(parts) > 1 else start
    if start and end and end < start:
        end = build(parts[-1], start.year + 1)
    return (start.isoformat() if start else None), (end.isoformat() if end else None)


def extract_tournaments(html, wiki, today):
    """チームページ上部の出場予定/開催中の大会一覧。"""
    out = []
    for it in re.findall(r'<div class="tournaments-list-item">(.*?)(?=<div class="tournaments-list-item">|\Z)',
                         html, re.S):
        nm = re.search(r'tournaments-list-item&#95;&#95;name">\s*<a href="([^"]+)"[^>]*>(.*?)</a>', it, re.S)
        if not nm:
            continue
        dt = re.search(r'tournaments-list-item&#95;&#95;date">(.*?)</div>', it, re.S)
        date_text = text_of(dt.group(1)) if dt else ""
        start, end = _range_dates(date_text, today)
        out.append({
            "wiki": wiki,
            "name": text_of(nm.group(2)),
            "url": "https://liquipedia.net" + nm.group(1),
            "date_text": date_text,
            "start": start,
            "end": end,
        })
    # 同じ大会が複数回出てくることがあるので URL で重複排除
    seen, uniq = set(), []
    for t in out:
        if t["url"] in seen:
            continue
        seen.add(t["url"])
        uniq.append(t)
    return uniq


# ---------------------------------------------------------------- main

def collect(ttl=CACHE_TTL):
    today = datetime.now(JST).date()
    matches, tournaments, achievements, pages = [], [], [], {}

    for wiki, division in WIKIS.items():
        print(f"  Liquipedia: {wiki} …", flush=True)
        html = page_html(wiki, TEAM_PAGE, ttl)
        if not html:
            continue
        pages[wiki] = f"https://liquipedia.net/{wiki}/{TEAM_PAGE.replace(' ', '_')}"
        for m in extract_matches(html, wiki):
            m["division"] = division
            matches.append(m)
        for t in extract_tournaments(html, wiki, today):
            t["division"] = division
            tournaments.append(t)
        for a in extract_achievements(html, wiki):
            a["division"] = division
            achievements.append(a)

    return {
        "generated_at": datetime.now(JST).isoformat(timespec="seconds"),
        "team_pages": pages,
        "matches": matches,
        "tournaments": tournaments,
        "achievements": achievements,
    }


def main():
    ttl = 0 if "--force" in sys.argv else CACHE_TTL
    data = collect(ttl)
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n=> {OUT} (試合 {len(data['matches'])} / 大会 {len(data['tournaments'])}"
          f" / 戦績 {len(data['achievements'])})")
    for m in data["matches"]:
        print(f"    {m['date']} {m['time']} JST  [{m['division']}] "
              f"vs {m['opponent'] or '?'} — {m['tournament']}")
    for a in sorted(data["achievements"], key=lambda x: x["date"], reverse=True)[:12]:
        print(f"    {a['date']} {a['place_text']:>8}  [{a['division']}] {a['tournament']}")


if __name__ == "__main__":
    main()
