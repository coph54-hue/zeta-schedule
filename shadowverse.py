#!/usr/bin/env python3
"""
Shadowverse Premier Series の公式サイトから ZETA DIVISION の試合を取得する。

Shadowverse は Liquipedia に wiki が無く、ZETA公式サイトもリーグ開幕時に
1本記事を出すだけで各節の日程までは載せないため、リーグ公式サイトを直接見る。

  https://ps.shadowverse-wb.com/26-27/schedule-results

節ごとの試合日・開始時刻・対戦相手・YouTube配信URL・スコアが載っている。
"""

import re
import sys
import urllib.request
from datetime import datetime, timedelta, timezone
from html import unescape

JST = timezone(timedelta(hours=9))
SEASON = "26-27"
BASE = f"https://ps.shadowverse-wb.com/{SEASON}"
SCHEDULE_URL = f"{BASE}/schedule-results"
TEAMS_URL = f"{BASE}/teams"
TEAM_NAME = "ZETA DIVISION"

UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0 Safari/537.36"}


def fetch(url):
    try:
        req = urllib.request.Request(url, headers=UA)
        with urllib.request.urlopen(req, timeout=40) as r:
            return r.read().decode("utf-8", "ignore")
    except Exception as e:                                      # noqa: BLE001
        print(f"  ! Shadowverse: {url}: {e}", file=sys.stderr)
        return ""


def _text(html):
    return re.sub(r"\s+", " ", unescape(re.sub("<[^>]+>", " ", html))).strip()


def _blocks(html, cls):
    """class="cls" の div を、次の同じ class か末尾までで区切って返す。"""
    marker = f'<div class="{cls}"'
    out, i = [], html.find(marker)
    while i >= 0:
        j = html.find(marker, i + 1)
        out.append(html[i: j if j > 0 else len(html)])
        i = j
    return out


def parse_schedule(html):
    """ZETA が出場する試合を抽出する。"""
    out = []
    for section in _blocks(html, "results__round"):
        rt = re.search(r'results__round-title">(.*?)</p>', section, re.S)
        round_name = _text(rt.group(1)) if rt else ""

        for match in _blocks(section, "results__match"):
            y = re.search(r'results__date-year">(.*?)</p>', match, re.S)
            nums = re.findall(r'results__date-num">(.*?)</p>', match, re.S)
            if not y or len(nums) < 2:
                continue
            try:
                d = datetime(int(_text(y.group(1))), int(_text(nums[0])), int(_text(nums[1])))
            except ValueError:
                continue

            tm = re.search(r'results__date-time">(.*?)</p>', match, re.S)
            time_ = None
            if tm:
                m = re.search(r"(\d{1,2}):(\d{2})", _text(tm.group(1)))
                if m:
                    time_ = f"{int(m.group(1)):02d}:{m.group(2)}"

            lb = re.search(r'results__date-round-text">(.*?)</p>', match, re.S)
            label = _text(lb.group(1)) if lb else round_name

            streams = []
            sns = re.search(r'results__match-date-sns">(.*?)</div>', match, re.S)
            if sns:
                for href, text in re.findall(r'<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>',
                                             sns.group(1), re.S):
                    if "youtube" in href or "twitch" in href:
                        streams.append({"url": href, "label": _text(text) or "配信"})

            # 1日に複数試合があるので、ZETA が入っている試合だけ拾う
            for game in _blocks(match, "results__game"):
                names = [_text(n) for n in
                         re.findall(r'results__team-name">(.*?)</p>', game, re.S)]
                if TEAM_NAME not in names:
                    continue
                scores = [_text(s) for s in
                          re.findall(r'results__score-num[^"]*">(.*?)</p>', game, re.S)]
                opponent = next((n for n in names if n != TEAM_NAME), None)

                zeta_score = opp_score = None
                if len(names) == 2 and len(scores) == 2:
                    idx = names.index(TEAM_NAME)
                    try:
                        zeta_score, opp_score = int(scores[idx]), int(scores[1 - idx])
                    except ValueError:
                        zeta_score = opp_score = None

                out.append({
                    "date": d.strftime("%Y-%m-%d"),
                    "time": time_,
                    "round": round_name,
                    "label": label,
                    "opponent": opponent,
                    "score": None if zeta_score is None else f"{zeta_score}-{opp_score}",
                    "won": None if zeta_score is None else zeta_score > opp_score,
                    "streams": streams,
                })
    out.sort(key=lambda m: (m["date"], m["time"] or "99:99"))
    return out


def parse_roster(html):
    """リーグ公式のチームページから Shadowverse の出場メンバーを取る。"""
    for item in _blocks(html, "teams__item"):
        name = re.search(r'teams__item-name">(.*?)</p>', item, re.S)
        if not name or _text(name.group(1)) != TEAM_NAME:
            continue
        roster = re.search(r'teams__item-roster">(.*)', item, re.S)
        scope = roster.group(1) if roster else item
        names = re.findall(r'teams__player-name">(.*?)</p>', scope, re.S)
        return [_text(n) for n in dict.fromkeys(names) if _text(n)]
    return []


def collect():
    sched_html = fetch(SCHEDULE_URL)
    matches = parse_schedule(sched_html) if sched_html else []
    roster = parse_roster(fetch(TEAMS_URL)) if matches else []
    return {
        "generated_at": datetime.now(JST).isoformat(timespec="seconds"),
        "source": SCHEDULE_URL,
        "tournament": f"Shadowverse Premier Series {SEASON}",
        "roster": roster,
        "matches": matches,
    }


def main():
    d = collect()
    print(f"{d['tournament']}  出場メンバー: {', '.join(d['roster']) or '不明'}")
    print(f"ZETA の試合 {len(d['matches'])}件")
    for m in d["matches"]:
        res = f" {m['score']}" + ("勝" if m["won"] else "敗") if m["score"] else ""
        print(f"  {m['date']} {m['time'] or '--:--'} {m['label']:12} vs {m['opponent']}{res}"
              f"  配信{len(m['streams'])}件")


if __name__ == "__main__":
    main()
