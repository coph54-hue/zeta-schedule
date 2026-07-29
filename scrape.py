#!/usr/bin/env python3
"""
ZETA DIVISION 大会スケジュール スクレイパー

zetadivision.com から以下を取得して data.json を生成する。

  1. 部門ごとの所属メンバー          <- /team/<slug>
  2. 「〜に出場」ニュース記事         <- /news (ページ送り)
     - 部門タグ / 選手タグ
     - 「■日程(日本時間)」ブロックの試合日・開始時刻
     - 「■公式配信」の配信 URL

CREATOR 部門、および肩書きが CREATOR のメンバーは「選手」に含めない。
"""

import json
import re
import sys
import time
import unicodedata
import urllib.request
import urllib.error
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from html import unescape
from pathlib import Path
from urllib.parse import unquote

BASE = "https://zetadivision.com"
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0 Safari/537.36"}
OUT = Path(__file__).with_name("data.json")

# /team/<slug> -> 表示名と競技形態。
# kind: "team"       = チーム競技(部門単位で試合が行われる)
#       "individual" = 個人競技(選手ごとに出場大会が異なる)
TEAMS = {
    "valorant":         ("VALORANT",            "team"),
    "valorant-academy": ("VALORANT ACADEMY",    "team"),
    "overwatch":        ("OVERWATCH",           "team"),
    "apex-legends":     ("APEX LEGENDS",        "team"),
    "brawl-stars":      ("BRAWL STARS",         "team"),
    "identityv":        ("IDENTITY V",          "team"),
    "pokemon-unite":    ("POKÉMON UNITE",       "team"),
    "fortnite":         ("FORTNITE",            "team"),
    "30874":            ("STREET FIGHTER",      "individual"),
    "guilty-gear":      ("GUILTY GEAR",         "individual"),
    "2xko":             ("2XKO",                "individual"),
    "super-smash-bros": ("SUPER SMASH BROS.",   "individual"),
    "teamfight-tactics":("TEAMFIGHT TACTICS",   "individual"),
    "tcg":              ("TCG",                 "individual"),
    "emotorsports":     ("EMOTORSPORTS",        "individual"),
    "fc":               ("FC",                  "individual"),
}

# ニュース記事の #部門 タグ表記 -> TEAMS の表示名
DEPT_ALIAS = {
    "VALORANT": "VALORANT",
    "VALORANT ACADEMY": "VALORANT ACADEMY",
    "OVERWATCH": "OVERWATCH",
    "APEX LEGENDS": "APEX LEGENDS",
    "BRAWL STARS": "BRAWL STARS",
    "BrawlStars": "BRAWL STARS",
    "IdentityV": "IDENTITY V",
    "IDENTITY V": "IDENTITY V",
    "第五人格": "IDENTITY V",
    "POKEMON UNITE": "POKÉMON UNITE",
    "POKÉMON UNITE": "POKÉMON UNITE",
    "FORTNITE": "FORTNITE",
    "STREET FIGHTER": "STREET FIGHTER",
    "GUILTY GEAR": "GUILTY GEAR",
    "2XKO": "2XKO",
    "SUPER SMASH BROS.": "SUPER SMASH BROS.",
    "大乱闘スマッシュブラザーズ": "SUPER SMASH BROS.",
    "TEAMFIGHT TACTICS": "TEAMFIGHT TACTICS",
    "TFT": "TEAMFIGHT TACTICS",
    "TCG": "TCG",
    "SHADOWVERSE": "TCG",
    "EMOTORSPORTS": "EMOTORSPORTS",
    "FC": "FC",
}

STREAM_HOSTS = ("youtube.com", "youtu.be", "twitch.tv", "openrec.tv",
                "nicovideo.jp", "live.nicovideo.jp", "bilibili", "kick.com",
                "afreecatv.com", "soop.live")


# ---------------------------------------------------------------- http

def fetch(url, retries=3):
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=40) as r:
                return r.read().decode("utf-8", "ignore")
        except Exception as e:                                  # noqa: BLE001
            if attempt == retries - 1:
                print(f"  ! fetch failed {url}: {e}", file=sys.stderr)
                return ""
            time.sleep(1.5 * (attempt + 1))
    return ""


def sanitize(html):
    """
    Google スプレッドシートから貼り付けられた data-sheets-* 属性を除去する。

    一部の記事にはこの属性の中に編集用テンプレート("■公式配信" 等の文字列を含む)が
    そのまま残っており、見出しの検出を誤らせるため先に落とす。
    """
    html = re.sub(r'\sdata-sheets-[a-z-]+="[^"]*"', "", html)
    # 見出しや区切りに使われるダッシュは実体参照のままだと正規表現に掛からない
    for ent, ch in (("&#8211;", "–"), ("&ndash;", "–"),
                    ("&#8212;", "—"), ("&mdash;", "—"),
                    ("&nbsp;", " ")):
        html = html.replace(ent, ch)
    return html


def strip_tags(html):
    html = re.sub(r"<br\s*/?>", "\n", html, flags=re.I)
    html = re.sub(r"</p>", "\n", html, flags=re.I)
    html = re.sub(r"<[^>]+>", "", html)
    return unescape(html).replace("\xa0", " ")


# ---------------------------------------------------------------- roster

def scrape_roster():
    """部門ごとのメンバー一覧を取得する。"""
    def one(item):
        slug, (name, kind) = item
        html = fetch(f"{BASE}/team/{slug}")
        members = []
        for href, body in re.findall(
                r'<a class="memberCard" href="([^"]+)">(.*?)</a>', html, re.S):
            nm = re.search(r'memberCard__name">\s*<p class="note">(.*?)</p>', body, re.S)
            at = re.search(r'memberCard__attribute">\s*<p class="note">(.*?)</p>', body, re.S)
            if not nm:
                continue
            role = strip_tags(at.group(1)).strip() if at else ""
            img = re.search(r'data-pagespeed-lazy-src="([^"]+)"', body) or \
                  re.search(r'<img[^>]+src="(https://[^"]+)"', body)
            members.append({
                "name": strip_tags(nm.group(1)).strip(),
                "role": role,
                "url": href,
                "image": img.group(1) if img else None,
            })
        return slug, {"slug": slug, "name": name, "kind": kind, "members": members}

    with ThreadPoolExecutor(8) as ex:
        results = dict(ex.map(one, TEAMS.items()))
    return [results[s] for s in TEAMS if s in results]


# ---------------------------------------------------------------- news list

def news_urls(max_pages=12):
    """ニュース一覧をページ送りして記事 URL を集める。"""
    urls, seen = [], set()
    for p in range(1, max_pages + 1):
        html = fetch(BASE + "/news" if p == 1 else f"{BASE}/news/page/{p}")
        if not html:
            break
        found = re.findall(r'href="(https://zetadivision\.com/news/\d{4}/\d{2}/\d{2}/\d+)"', html)
        new = [u for u in found if u not in seen]
        if not new:
            break
        for u in new:
            seen.add(u)
            urls.append(u)
    return urls


# ---------------------------------------------------------------- date parsing

JP_DATE = re.compile(r"(?:(\d{4})年)?\s*(\d{1,2})月(\d{1,2})日")
JP_TIME = re.compile(r"(\d{1,2})[:：](\d{2})")


def _normalize(text):
    return unicodedata.normalize("NFKC", text)


def parse_schedule_block(body_text, published):
    """
    「■日程(日本時間)」以降の行から (日付, 開始時刻, ラベル) を拾う。

    例: "DAY 3 : 2026年7月30日(木) 19:00~ vs FS"
        "8月28日(金) 〜 8月30日(日)"
    """
    m = re.search(r"■\s*日程[^\n]*\n(.*?)(?=\n\s*■|\Z)", body_text, re.S)
    # 「■日程」節がある記事は日程表として厳密に扱い、無い記事は本文からの推定とする
    strict = m is not None
    section = m.group(1) if m else body_text
    entries, seen = [], set()
    published_year = published.year

    def build(y, mo, d, allow_fix):
        """(年, 月, 日) から date を作る。年の書き誤りは日程表のときだけ補正する。"""
        try:
            dt = date(int(y) if y else published_year, int(mo), int(d))
        except ValueError:
            return None, False
        if not allow_fix or dt >= published - timedelta(days=45):
            return dt, False
        for cand_year in (published_year, published_year + 1):
            try:
                cand = date(cand_year, int(mo), int(d))
            except ValueError:
                continue
            if published - timedelta(days=45) <= cand <= published + timedelta(days=400):
                return cand, True
        return dt, False

    for raw in section.split("\n"):
        line = _normalize(raw).strip()
        if not line or len(line) > 300:
            continue
        dates = JP_DATE.findall(line)
        if not dates:
            continue
        times = JP_TIME.findall(line)
        # 「A から B にかけて」「A ~ B」のような期間表記は 1 件にまとめる
        is_range = len(dates) >= 2 and re.search(r"[~〜\-–—]|から|まで|にかけて", line)
        targets = [dates[0]] if is_range else dates

        for idx, (y, mo, d) in enumerate(targets):
            dt, corrected = build(y, mo, d, strict)
            if dt is None:
                continue
            end = None
            if is_range:
                ey, emo, ed = dates[-1]
                end, _ = build(ey or y, emo, ed, strict)
                if end and end < dt:                    # 年跨ぎの期間
                    try:
                        end = date(end.year + 1, end.month, end.day)
                    except ValueError:
                        pass
            hhmm = None
            if times:
                h, mi = times[min(idx, len(times) - 1)]
                if int(h) < 24:
                    hhmm = f"{int(h):02d}:{mi}"
            label = re.sub(r"\s+", " ", line)
            if not strict and len(label) > 110:
                label = label[:110] + "…"
            key = (dt.isoformat(), hhmm)
            if key in seen:
                continue
            seen.add(key)
            entries.append({
                "date": dt.isoformat(),
                "end": end.isoformat() if end and end != dt else None,
                "time": hhmm,
                "label": label,
                "corrected": corrected,
                "approx": not strict,
            })
    entries.sort(key=lambda e: (e["date"], e["time"] or "99:99"))
    return entries


# ---------------------------------------------------------------- article

def parse_article(url, html):
    if not html:
        return None
    html = sanitize(html)
    t = re.search(r'<h1 class="singleNews__title">(.*?)</h1>', html, re.S)
    if not t:
        return None
    title = strip_tags(t.group(1)).strip()

    # 本文は入れ子 div を含むため、次のセクション/フッターまでを丸ごと取る
    start = html.find('<div class="singleNews__body">')
    body_html = ""
    if start >= 0:
        end = min(x for x in (
            html.find('class="singleNews__bottom"', start),
            html.find('class="sec-single-news__related"', start),
            html.find("</main>", start),
            len(html),
        ) if x > 0)
        body_html = html[start:end]

    tax = re.findall(r'singleNews__taxonomyItem" href="[^"]*\?t=([^&]+)&ts=(\w+)"', html)
    depts, persons, tournaments = [], [], []
    for val, kind in tax:
        val = unquote(unescape(val)).replace("+", " ").strip()
        bucket = {"department": depts, "person": persons, "tournament": tournaments}.get(kind)
        if bucket is not None and val not in bucket:
            bucket.append(val)

    date_m = re.search(r'singleNews__date">([^<]+)</div>', html)
    published = None
    if date_m:
        try:
            published = datetime.strptime(date_m.group(1).strip(), "%d %b %Y").date().isoformat()
        except ValueError:
            pass
    if not published:
        dm = re.search(r"/news/(\d{4})/(\d{2})/(\d{2})/", url)
        published = f"{dm.group(1)}-{dm.group(2)}-{dm.group(3)}" if dm else None

    text = strip_tags(body_html)

    # 選手個人のリンク欄 ("ZETA DIVISION - LINK" 以降) は配信欄と分けて扱う
    link_pos = re.search(r"ZETA\s*DIVISION\s*[-–—]\s*LINK", body_html)
    article_html = body_html[: link_pos.start()] if link_pos else body_html
    links_html = body_html[link_pos.start():] if link_pos else ""

    def collect(scope, only_streams=True):
        out = []
        for href, label in re.findall(r'<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', scope, re.S):
            if only_streams and not any(h in href for h in STREAM_HOSTS):
                continue
            if any(o["url"] == href for o in out):
                continue
            out.append({"url": href, "label": strip_tags(label).strip() or href})
        return out

    # 「■公式配信」節 -> 無ければ本文中の配信サイトへのリンク全般
    stream_sec = re.search(r"■\s*(?:公式)?配信[^\n<]*(.*?)(?=■|\Z)", article_html, re.S)
    streams = collect(stream_sec.group(1) if stream_sec else article_html)

    official = []
    off_sec = re.search(r"■\s*公式(?:情報|サイト|HP)(.*?)(?=■|\Z)", article_html, re.S)
    if off_sec:
        official = collect(off_sec.group(1), only_streams=False)

    # 選手ごとの配信チャンネル (個人競技のフォールバック視聴先)
    player_links = []
    for line in re.split(r"</p>|<br\s*/?>", links_html):
        nm = re.match(r"\s*(?:<[^>]+>\s*)*([^<>/–—-]{1,40}?)\s*[–—-]\s*<a", line)
        chans = collect(line)
        if nm and chans:
            player_links.append({"name": strip_tags(nm.group(1)).strip(), "channels": chans})

    pub_date = date.fromisoformat(published) if published else date.today()
    schedule = parse_schedule_block(text, pub_date)

    return {
        "url": url,
        "title": title,
        "published": published,
        "departments": depts,
        "persons": persons,
        "tournaments": tournaments,
        "schedule": schedule,
        "streams": streams,
        "official": official,
        "player_links": player_links,
        "excerpt": re.sub(r"\s+", " ", text).strip()[:400],
    }


def departments_from_title(title):
    """
    タイトル冒頭の「〜部門」から部門名を拾う。

    記事タグに部門が全部付いていないことがある
    (例: 「2XKO, GUILTY GEAR部門 – ...」でもタグは #2XKO だけ)ため、
    タグと突き合わせて補う。
    """
    head = title.split("部門", 1)[0] if "部門" in title else ""
    if not head or len(head) > 60:
        return []
    found = []
    for token in re.split(r"[,、/]", head):
        token = token.strip()
        if not token:
            continue
        for cand in (token, *token.split()):
            name = DEPT_ALIAS.get(cand) or DEPT_ALIAS.get(cand.upper())
            if name and name not in found:
                found.append(name)
                break
    return found


def tournament_name(title):
    """記事タイトルから大会名(『』内)を取り出す。"""
    m = re.search(r"『(.+?)』", title)
    return m.group(1) if m else title


# ---------------------------------------------------------------- Liquipedia 突き合わせ

# 大会名の略称。Liquipedia と ZETA で表記が違うため展開してから比較する。
ABBREV = {
    "vct": "valorant champions tour",
    "owcs": "overwatch champions series",
    "algs": "apex legends global series",
    "fncs": "fortnite championship series",
    "ijl": "identity v japan league",
    "ewc": "esports world cup",
    "bsc": "brawl stars championship",
    "pl": "pro league",
    "idv": "identity v",
}


def name_tokens(name):
    s = re.sub(r"[^0-9a-zA-Zぁ-んァ-ヶ一-龥]+", " ", (name or "").lower())
    out = set()
    for w in s.split():
        out.update(ABBREV.get(w, w).split())
    return out


def name_similarity(a, b):
    ta, tb = name_tokens(a), name_tokens(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / min(len(ta), len(tb))


def _span(event):
    if not event["schedule"]:
        return None, None
    return (event["schedule"][0]["date"],
            max(s.get("end") or s["date"] for s in event["schedule"]))


def pick_event(events, division, tournament, when=None):
    """
    Liquipedia の試合/大会に対応する ZETA 側の大会を選ぶ。

    日付が既存の会期に収まることを最優先し、名前の近さを補助的に使う。
    """
    best, best_score = None, 0.0
    for e in events:
        if division not in e["divisions"]:
            continue
        sim = name_similarity(tournament, e["tournament"])
        start, end = _span(e)
        date_hit = bool(when and start and start <= when <= end)
        score = (2.0 if date_hit else 0.0) + sim
        if score > best_score and (date_hit or sim >= 0.5):
            best, best_score = e, score
    return best


def merge_liquipedia(events, lp, roster_by_division):
    """
    Liquipedia の情報を反映する。食い違ったときは Liquipedia を正とし、
    ZETA 公式サイト側の値は conflicts に残して画面で説明できるようにする。
    """
    def ensure_lp(e, url, tournament):
        e.setdefault("liquipedia", {})
        e["liquipedia"].update({"url": url, "tournament": tournament})
        e.setdefault("conflicts", [])

    # --- 1. 試合単位(開始日時・対戦相手が入っている) ---
    for m in lp["matches"]:
        target = pick_event(events, m["division"], m["tournament"], m["date"])

        if target is None:
            events.append({
                "id": f"lp-{m['wiki']}-{m['timestamp']}",
                "tournament": m["tournament"],
                "title": f"{m['division']}部門 – 『{m['tournament']}』",
                "divisions": [m["division"]],
                "players": roster_by_division.get(m["division"], []),
                "schedule": [{
                    "date": m["date"], "end": None, "time": m["time"],
                    "label": f"vs {m['opponent'] or '?'}",
                    "corrected": False, "approx": False,
                    "source": "liquipedia", "opponent": m["opponent"],
                }],
                "streams": list(m["streams"]),
                "official": [],
                "player_links": [],
                "source": m["tournament_url"] or lp["team_pages"].get(m["wiki"]),
                "published": None,
                "excerpt": "",
                "reported": False,
                "from_liquipedia": True,
                "liquipedia": {"url": m["tournament_url"] or lp["team_pages"].get(m["wiki"]),
                               "tournament": m["tournament"]},
                "conflicts": [],
            })
            continue

        ensure_lp(target, m["tournament_url"] or lp["team_pages"].get(m["wiki"]), m["tournament"])

        hit = next((s for s in target["schedule"]
                    if s["date"] == m["date"] or
                    (s.get("end") and s["date"] <= m["date"] <= s["end"])), None)

        if hit is None:
            target["schedule"].append({
                "date": m["date"], "end": None, "time": m["time"],
                "label": f"vs {m['opponent'] or '?'}",
                "corrected": False, "approx": False,
                "source": "liquipedia", "opponent": m["opponent"],
            })
        else:
            if hit["date"] != m["date"]:
                # 会期表記の行に実際の試合日が入っていた場合は日付を確定させる
                target["conflicts"].append({
                    "field": "date", "date": m["date"],
                    "zeta": f"{hit['date']}〜{hit.get('end') or hit['date']}",
                    "liquipedia": m["date"],
                })
                hit["date"], hit["end"] = m["date"], None
            if hit.get("time") and hit["time"] != m["time"]:
                target["conflicts"].append({
                    "field": "time", "date": m["date"],
                    "zeta": hit["time"], "liquipedia": m["time"],
                })
                # ラベルに残った ZETA 側の時刻表記も Liquipedia の値に揃える
                hit["label"] = hit["label"].replace(hit["time"], m["time"])
            if not hit.get("time"):
                # 「開始時刻未発表」と書かれていた行に Liquipedia の時刻が入った
                hit["label"] = re.sub(r"\s*※?\s*(開始)?時刻未発表", "", hit["label"]).strip()
            hit["time"] = m["time"]
            hit["source"] = "liquipedia"
            hit["opponent"] = m["opponent"]
            hit["approx"] = False

        for st in m["streams"]:
            if not any(s["url"] == st["url"] for s in target["streams"]):
                target["streams"].append(dict(st, label=f"{st['label']} (Liquipedia)"))

    # --- 2. 大会単位(会期) ---
    for t in lp["tournaments"]:
        target = pick_event(events, t["division"], t["name"], t["start"])
        if target is None:
            if not t["start"]:
                continue
            events.append({
                "id": f"lp-{t['wiki']}-{re.sub(r'[^a-z0-9]+', '-', t['name'].lower())}",
                "tournament": t["name"],
                "title": f"{t['division']}部門 – 『{t['name']}』",
                "divisions": [t["division"]],
                "players": roster_by_division.get(t["division"], []),
                "schedule": [{
                    "date": t["start"], "end": t["end"], "time": None,
                    "label": f"会期 {t['date_text']}",
                    "corrected": False, "approx": False, "source": "liquipedia",
                }],
                "streams": [], "official": [], "player_links": [],
                "source": t["url"], "published": None, "excerpt": "",
                "reported": False, "from_liquipedia": True,
                "liquipedia": {"url": t["url"], "tournament": t["name"],
                               "period": {"start": t["start"], "end": t["end"]}},
                "conflicts": [],
            })
            continue

        ensure_lp(target, t["url"], t["name"])
        target["liquipedia"]["period"] = {"start": t["start"], "end": t["end"]}

        start, end = _span(target)
        if t["start"] and t["end"] and start and (start != t["start"] or end != t["end"]):
            target["conflicts"].append({
                "field": "period", "date": t["start"],
                "zeta": f"{start}〜{end}",
                "liquipedia": f"{t['start']}〜{t['end']}",
            })

    for e in events:
        e["schedule"].sort(key=lambda s: (s["date"], s["time"] or "99:99"))
    return events


# ---------------------------------------------------------------- main

def main():
    print("[1/3] 部門・メンバーを取得中 ...")
    teams = scrape_roster()
    for t in teams:
        print(f"    {t['name']}: {len(t['members'])}名")

    print("[2/3] ニュース記事一覧を取得中 ...")
    urls = news_urls()
    print(f"    {len(urls)} 件")

    print("[3/3] 記事を解析中 ...")
    with ThreadPoolExecutor(10) as ex:
        pages = list(ex.map(lambda u: (u, fetch(u)), urls))
    articles = [a for a in (parse_article(u, h) for u, h in pages) if a]

    events = []
    for a in articles:
        if "に出場" not in a["title"] and "へ出場" not in a["title"]:
            continue
        depts = []
        tagged = [DEPT_ALIAS[d] for d in a["departments"] if d in DEPT_ALIAS]
        for d in tagged + departments_from_title(a["title"]):
            if d not in depts:
                depts.append(d)
        if not depts:
            continue
        events.append({
            "id": a["url"].rsplit("/", 1)[-1],
            "tournament": tournament_name(a["title"]),
            "title": a["title"],
            "divisions": depts,
            "players": a["persons"],
            "schedule": a["schedule"],
            "streams": a["streams"],
            "official": a["official"],
            "player_links": a["player_links"],
            "source": a["url"],
            "published": a["published"],
            "excerpt": a["excerpt"],
        })

    # 「結果報告」記事が出ている大会は終了済みとしてマークする
    reported = set()
    for a in articles:
        if "結果報告" in a["title"]:
            reported.add(tournament_name(a["title"]))
    for e in events:
        e["reported"] = e["tournament"] in reported
        e.setdefault("conflicts", [])

    # 手動補完分(公式告知がまだ出ていない大会)を追加する
    extra_path = Path(__file__).with_name("extra_events.json")
    if extra_path.exists():
        known = {name_tokens(e["tournament"]) and e["tournament"].lower() for e in events}
        for e in json.loads(extra_path.read_text(encoding="utf-8")).get("events", []):
            if e["tournament"].lower() in known:
                continue
            e.setdefault("conflicts", [])
            events.append(e)
        print(f"    手動補完: {sum(1 for e in events if e.get('manual'))}件")

    # Liquipedia を突き合わせる(食い違いは Liquipedia 側を採用)
    lp_info = None
    if "--no-liquipedia" not in sys.argv:
        print("[4/4] Liquipedia と突き合わせ中 ...")
        try:
            import liquipedia
            lp = liquipedia.collect(0 if "--force" in sys.argv else liquipedia.CACHE_TTL)
            roster = {t["name"]: [m["name"] for m in t["members"] if "ATHLETE" in m["role"]]
                      for t in teams}
            merge_liquipedia(events, lp, roster)
            lp_info = {"generated_at": lp["generated_at"], "team_pages": lp["team_pages"],
                       "matches": len(lp["matches"]), "tournaments": len(lp["tournaments"])}
        except Exception as e:                                  # noqa: BLE001
            print(f"  ! Liquipedia の取得に失敗しました: {e}", file=sys.stderr)

    data = {
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "source": f"{BASE}/members",
        "liquipedia": lp_info,
        "teams": teams,
        "events": events,
    }
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n=> {OUT} に書き出しました (部門 {len(teams)} / 大会 {len(events)})")
    conflicts = [(e, c) for e in events for c in e.get("conflicts", [])]
    if conflicts:
        print(f"\n  ZETA公式サイトと Liquipedia の相違 {len(conflicts)}件 "
              f"(Liquipedia を採用):")
        for e, c in conflicts:
            print(f"    [{'/'.join(e['divisions'])}] {e['tournament']} {c['date']} "
                  f"{c['field']}: ZETA={c['zeta']} -> Liquipedia={c['liquipedia']}")
    lp_events = [e for e in events if e.get("liquipedia")]
    print(f"\n  Liquipedia で確認できた大会: {len(lp_events)}件")


if __name__ == "__main__":
    main()
