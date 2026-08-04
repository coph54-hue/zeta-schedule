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
        "text": text,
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


# ---------------------------------------------------------------- 結果(順位)の抽出

# 本文中の順位表現。前にあるものほど信頼できる。
PLACE_PATTERNS = [
    r"最終順位\s*(\d+)\s*位",
    r"総合順位\s*(\d+)\s*位",
    r"総合\s*(\d+)\s*位",
    r"(\d+)\s*位\s*(?:で|にて|フィニッシュ)",
]


def _place_from_text(text):
    for pat in PLACE_PATTERNS:
        m = re.search(pat, text)
        if m:
            return int(m.group(1))
    return None


def _place_from_title(title):
    """タイトル末尾の「優勝」「準優勝」「3位」などを拾う。"""
    tail = title.split("』")[-1] if "』" in title else title
    if "準優勝" in tail:
        return 2
    if "優勝" in tail:
        return 1
    m = re.search(r"(\d+)\s*位", tail)
    return int(m.group(1)) if m else None


def is_result_article(title):
    if "に出場" in title or "へ出場" in title or "を開催" in title:
        return False
    return bool("結果報告" in title or "優勝" in title
                or re.search(r"』\s*[^『]{0,20}?\d+\s*位", title))


def parse_result(article):
    """
    結果報告記事から順位を取り出す。

    個人競技の記事は「ももちは、…最終順位25位にて大会を終えました。」のように
    選手ごとに書かれているので、選手名で区切って個別の順位も拾う。
    """
    title, text = article["title"], article.get("text", "")

    # 「ももちは…最終順位25位にて」「…進出したひぐちでしたが」のように書き方が揺れるので、
    # 「その文に出てくる選手名がちょうど1人」なら以降はその選手の話とみなす。
    # 順位を1つ拾ったら文脈をリセットし、取り違えるくらいなら付けない方に倒す。
    per_player, current = [], None
    names = article.get("persons", [])
    for sentence in re.split(r"[。\n]", text):
        s = sentence.strip()
        if not s or s in names:
            continue
        found = [n for n in names if n in s]
        if len(found) == 1:
            current = found[0]
        elif len(found) > 1:
            current = None
        place = _place_from_text(s)
        if place is not None and current:
            if not any(p["name"] == current for p in per_player):
                per_player.append({"name": current,
                                   "place": place,
                                   "place_text": f"{place}位"})
            current = None

    overall = _place_from_title(title)
    if overall is None and per_player:
        # 個人競技は選手ごとに順位が違うので、代表値には最高順位を使う
        overall = min(p["place"] for p in per_player)
    if overall is None:
        overall = _place_from_text(text)

    if overall is None and not per_player:
        return None
    return {
        "place": overall,
        "place_text": f"{overall}位" if overall else None,
        "players": per_player,
        "source": "zeta",
        "url": article["url"],
    }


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
    # Pokémon -> Pokemon のようにアクセント記号を落としてから比較する
    s = unicodedata.normalize("NFKD", (name or "").lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = re.sub(r"[^0-9a-zぁ-んァ-ヶ一-龥]+", " ", s)
    out = set()
    for w in s.split():
        for part in ABBREV.get(w, w).split():
            # Championship / Championships のような単複差を吸収する
            if len(part) > 4 and part.endswith("s"):
                part = part[:-1]
            out.add(part)
    return out


def name_similarity(a, b):
    ta, tb = name_tokens(a), name_tokens(b)
    if not ta or not tb:
        return 0.0
    common = ta & tb
    # 「CEO 2026」と「Evo 2026」のように年号しか一致していないものは別大会とみなす
    if not any(not t.isdigit() for t in common):
        return 0.0
    return len(common) / min(len(ta), len(tb))


def _span(event):
    if not event["schedule"]:
        return None, None
    return (event["schedule"][0]["date"],
            max(s.get("end") or s["date"] for s in event["schedule"]))


def pick_event_for_result(events, division, tournament, when):
    """
    順位を紐づける大会を選ぶ。

    シリーズ物(IJL 2025 Fall / IJL 2026 Summer など)は名前がよく似ているため、
    名前だけで一致させると別の開催回の順位を取り違える。
    結果の日付が大会の会期に収まっていることを必須条件にする。
    """
    if not when:
        return None
    best, best_sim = None, 0.0
    for e in events:
        if division not in e["divisions"]:
            continue
        start, end = _span(e)
        if not start:
            continue
        # 結果は最終日付近の日付で登録されるため、後ろに少し余裕を持たせる
        lo = (date.fromisoformat(start) - timedelta(days=3)).isoformat()
        hi = (date.fromisoformat(end) + timedelta(days=14)).isoformat()
        if not (lo <= when <= hi):
            continue
        sim = name_similarity(tournament, e["tournament"])
        if sim > best_sim and sim >= 0.5:
            best, best_sim = e, sim
    return best


def pick_event_for_participation(events, divisions, name, url, start, end):
    """
    Liquipedia で見つけた出場を、既にある大会に紐づけるか新規にするかを決める。

    これは「別の大会かもしれないもの」を扱うので、pick_event より条件を厳しくする。
    同じ Liquipedia ページか、名前がかなり近くて会期が重なる場合だけ同一とみなす。
    """
    same_div = [e for e in events if set(divisions) & set(e["divisions"])]

    for e in same_div:
        if (e.get("liquipedia") or {}).get("url") == url:
            return e

    best, best_sim = None, 0.0
    for e in same_div:
        sim = name_similarity(name, e["tournament"])
        if sim < 0.8:
            continue
        s, en = _span(e)
        # 日程がまだ入っていない大会(ZETA の記事に「■日程」節が無い等)は名前だけで判断する
        overlap = s is None or not (en < start or s > end)
        if overlap and sim > best_sim:
            best, best_sim = e, sim
    return best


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

    # --- 2.5 開催予定の大会から見つけた出場 ---
    # ZETA公式の出場告知が出ていない大会をここで拾う。
    for p in lp.get("participation", []):
        target = pick_event_for_participation(
            events, p["divisions"], p["name"], p["url"], p["start"], p["end"])
        if target:
            ensure_lp(target, p["url"], p["name"])
            target["liquipedia"].setdefault("period",
                                            {"start": p["start"], "end": p["end"]})
            for st in p["streams"]:
                if not any(s["url"] == st["url"] for s in target["streams"]):
                    target["streams"].append(dict(st, label=f"{st['label']} (Liquipedia)"))

            # ZETA の記事に日程が無い(「■日程」節が無い等)大会は会期を補う
            covered = any(s["date"] <= p["end"] and (s.get("end") or s["date"]) >= p["start"]
                          for s in target["schedule"])
            if not covered:
                target["schedule"].append({
                    "date": p["start"],
                    "end": p["end"] if p["end"] != p["start"] else None,
                    "time": None,
                    "label": p.get("tier") or "Liquipedia の出場者一覧に掲載",
                    "corrected": False, "approx": False, "source": "liquipedia",
                })
            continue

        players = p["players"] or sorted({
            n for d in p["divisions"] for n in roster_by_division.get(d, [])})
        events.append({
            "id": f"lp-part-{p['wiki']}-{re.sub(r'[^a-z0-9]+', '-', p['page'].lower())}",
            "tournament": p["name"],
            "title": f"{'/'.join(p['divisions'])}部門 – 『{p['name']}』",
            "divisions": p["divisions"],
            "players": players,
            "schedule": [{
                "date": p["start"], "end": p["end"] if p["end"] != p["start"] else None,
                "time": None,
                "label": p.get("tier") or "Liquipedia の出場者一覧に掲載",
                "corrected": False, "approx": False, "source": "liquipedia",
            }],
            "streams": list(p["streams"]),
            "official": [],
            "player_links": [],
            "source": p["url"],
            "published": None,
            "excerpt": (f"Liquipedia の「開催予定の大会」から検出。"
                        f"ZETA公式サイトの出場告知はまだ出ていません。"),
            "reported": False,
            "result": None,
            "from_liquipedia": True,
            "liquipedia": {"url": p["url"], "tournament": p["name"],
                           "period": {"start": p["start"], "end": p["end"]},
                           "tier": p.get("tier")},
            "conflicts": [],
        })

    # --- 3. 戦績(順位) ---
    # 1つの大会に複数の戦績(予選1・予選2 など)が当たることがあるので、
    # イベントごとに最新の日付のものだけを採用する。
    by_event = {}
    for a in lp.get("achievements", []):
        target = pick_event_for_result(events, a["division"], a["tournament"], a["date"])
        if target is None:
            continue
        key = id(target)
        if key not in by_event or a["date"] > by_event[key][1]["date"]:
            by_event[key] = (target, a)

    for target, a in by_event.values():
        ensure_lp(target, a["url"] or target.get("liquipedia", {}).get("url"), a["tournament"])
        old = target.get("result")
        if old and old.get("place") and old["place"] != a["place"]:
            target["conflicts"].append({
                "field": "place", "date": a["date"],
                "zeta": old["place_text"] or f"{old['place']}位",
                "liquipedia": a["place_text"],
            })
        target["result"] = {
            "place": a["place"],
            "place_text": a["place_text"],
            # 選手ごとの順位は Liquipedia には無いので ZETA 側の情報を残す
            "players": (old or {}).get("players", []),
            "source": "liquipedia",
            "url": a["url"],
            "zeta_place_text": (old or {}).get("place_text") if old else None,
        }

    for e in events:
        e["schedule"].sort(key=lambda s: (s["date"], s["time"] or "99:99"))
    return events


def merge_startgg(events, sg, roster_by_division):
    """
    start.gg のエントリー情報を反映する。

    格闘ゲームは start.gg のエントリーが最も早く出るため、
    ZETA公式にも Liquipedia にも載っていない出場をここで拾える。
    """
    for p in sg.get("participation", []):
        divisions = [p["division"]]
        target = pick_event_for_participation(
            events, divisions, p["tournament"], p["url"], p["start"], p["end"])

        if target is not None:
            target.setdefault("conflicts", [])
            target.setdefault("startgg", {"url": p["url"], "event": p["event"]})
            if p["players"] and not target["players"]:
                target["players"] = p["players"]
            for st in p["streams"]:
                if not any(s["url"] == st["url"] for s in target["streams"]):
                    target["streams"].append(dict(st, label=f"{st['label']} (start.gg)"))
            if not any(o["url"] == p["url"] for o in target["official"]):
                target["official"].append({"url": p["url"], "label": "start.gg"})
            covered = any(s["date"] <= p["end"] and (s.get("end") or s["date"]) >= p["start"]
                          for s in target["schedule"])
            if not covered:
                target["schedule"].append({
                    "date": p["start"],
                    "end": p["end"] if p["end"] != p["start"] else None,
                    "time": p.get("start_time"),
                    "label": "start.gg のエントリー一覧に掲載",
                    "corrected": False, "approx": False, "source": "startgg",
                })
            continue

        events.append({
            "id": f"sgg-{re.sub(r'[^a-z0-9]+', '-', p['url'].lower())[-60:]}",
            "tournament": p["tournament"],
            "title": f"{p['division']}部門 – 『{p['tournament']}』",
            "divisions": divisions,
            "players": p["players"] or roster_by_division.get(p["division"], []),
            "schedule": [{
                "date": p["start"],
                "end": p["end"] if p["end"] != p["start"] else None,
                "time": p.get("start_time"),
                "label": p["event"] + (f"（{p['location']}）" if p.get("location") else ""),
                "corrected": False, "approx": False, "source": "startgg",
            }],
            "streams": list(p["streams"]),
            "official": [{"url": p["url"], "label": "start.gg"}],
            "player_links": [],
            "source": p["url"],
            "published": None,
            "excerpt": "start.gg のエントリー一覧から検出。",
            "reported": False, "result": None,
            "from_startgg": True,
            "startgg": {"url": p["url"], "event": p["event"]},
            "conflicts": [],
        })
    return events


def merge_shadowverse(events, sv, roster_by_division):
    """
    Shadowverse Premier Series の公式サイトの日程を反映する。

    Shadowverse は Liquipedia に wiki が無く、ZETA公式サイトも開幕告知しか出さないため、
    リーグ公式サイトを最も確かな情報として扱う。
    """
    matches = sv.get("matches") or []
    if not matches:
        return events

    name = sv["tournament"]
    target = pick_event(events, "TCG", name, matches[0]["date"])
    players = sv.get("roster") or roster_by_division.get("TCG", [])

    if target is None:
        target = {
            "id": "shadowverse-premier-series",
            "tournament": name,
            "title": f"TCG部門 SHADOWVERSE – 『{name}』",
            "divisions": ["TCG"],
            "players": players,
            "schedule": [], "streams": [], "official": [], "player_links": [],
            "source": sv["source"], "published": None,
            "excerpt": "Shadowverse Premier Series 公式サイトから取得。",
            "reported": False, "result": None, "conflicts": [],
            "from_shadowverse": True,
        }
        events.append(target)
    else:
        target.setdefault("conflicts", [])
        if players:
            target["players"] = players

    target["shadowverse"] = {"url": sv["source"], "roster": sv.get("roster", [])}
    if not any(o["url"] == sv["source"] for o in target["official"]):
        target["official"].append({"url": sv["source"], "label": "HP（リーグ公式・日程/結果）"})

    for m in matches:
        # 対戦相手は画面側で別に出すのでラベルには入れない
        label = m["label"]
        if m["score"]:
            label += f"  {m['score']} {'WIN' if m['won'] else 'LOSE'}"

        hit = next((s for s in target["schedule"] if s["date"] == m["date"]), None)
        if hit is None:
            target["schedule"].append({
                "date": m["date"], "end": None, "time": m["time"], "label": label,
                "corrected": False, "approx": False, "source": "shadowverse",
                "opponent": m["opponent"],
            })
        else:
            if hit.get("time") and m["time"] and hit["time"] != m["time"]:
                target["conflicts"].append({
                    "field": "time", "date": m["date"],
                    "zeta": hit["time"], "liquipedia": m["time"],
                    "source": "Shadowverse Premier Series 公式",
                })
            hit["time"] = m["time"] or hit.get("time")
            hit["label"] = label
            hit["opponent"] = m["opponent"]
            hit["source"] = "shadowverse"
            hit["approx"] = False

        for st in m["streams"]:
            if not any(s["url"] == st["url"] for s in target["streams"]):
                target["streams"].append(st)

    target["schedule"].sort(key=lambda s: (s["date"], s["time"] or "99:99"))
    return events


# ---------------------------------------------------------------- main

def main():
    print("[1/5] 部門・メンバーを取得中 ...")
    teams = scrape_roster()
    for t in teams:
        print(f"    {t['name']}: {len(t['members'])}名")

    print("[2/5] ニュース記事一覧を取得中 ...")
    urls = news_urls()
    print(f"    {len(urls)} 件")

    print("[3/5] 記事を解析中 ...")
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

    # 結果報告記事から順位を取り出し、同じ大会の出場記事に紐づける。
    # 「Pokémon Japan Championships 2026」のように部門をまたいで同名の大会があるため、
    # 大会名だけでなく部門も一致することを条件にする。
    results = []
    for a in articles:
        if not is_result_article(a["title"]):
            continue
        r = parse_result(a)
        if not r:
            continue
        depts = [DEPT_ALIAS[d] for d in a["departments"] if d in DEPT_ALIAS]
        depts += [d for d in departments_from_title(a["title"]) if d not in depts]
        results.append({"tournament": tournament_name(a["title"]),
                        "divisions": depts, "result": r})

    for e in events:
        e.setdefault("conflicts", [])
        # 開催回違い(IJL 2025 Fall / 2026 Summer 等)を取り違えないよう大会名は完全一致で引く
        hit = next((r for r in results
                    if r["tournament"] == e["tournament"]
                    and (not r["divisions"] or set(r["divisions"]) & set(e["divisions"]))), None)
        e["result"] = hit["result"] if hit else None
        e["reported"] = any(r["tournament"] == e["tournament"] for r in results)
    print(f"    結果報告から順位を取得: {sum(1 for e in events if e.get('result'))}件"
          f" / 結果報告記事 {len(results)}件")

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

    # Shadowverse はリーグ公式サイトから日程を取る
    roster = {t["name"]: [m["name"] for m in t["members"] if "ATHLETE" in m["role"]]
              for t in teams}
    if "--no-shadowverse" not in sys.argv:
        print("[4/5] Shadowverse Premier Series 公式サイトを取得中 ...")
        try:
            import shadowverse
            sv = shadowverse.collect()
            merge_shadowverse(events, sv, roster)
            print(f"    ZETA の試合 {len(sv['matches'])}件")
        except Exception as e:                                  # noqa: BLE001
            print(f"  ! Shadowverse の取得に失敗しました: {e}", file=sys.stderr)

    # start.gg (格闘ゲームのエントリー)。STARTGG_TOKEN が無ければ何もしない
    sg_info = None
    if "--no-startgg" not in sys.argv:
        try:
            import startgg
            sg = startgg.collect(ttl=0 if "--force" in sys.argv else startgg.CACHE_TTL)
            if sg.get("enabled"):
                print("[+] start.gg のエントリーを確認中 ...")
                merge_startgg(events, sg, roster)
                sg_info = {"participation": len(sg["participation"])}
                print(f"    {len(sg['participation'])}件の出場を検出")
            else:
                print(f"[-] start.gg はスキップ（{sg.get('reason')}）")
        except Exception as e:                                  # noqa: BLE001
            print(f"  ! start.gg の取得に失敗しました: {e}", file=sys.stderr)

    # Liquipedia を突き合わせる(食い違いは Liquipedia 側を採用)
    lp_info = None
    if "--no-liquipedia" not in sys.argv:
        print("[5/5] Liquipedia と突き合わせ中 ...")
        try:
            import liquipedia
            member_divisions = {}
            for div, names in roster.items():
                for n in names:
                    member_divisions.setdefault(n, []).append(div)
            lp = liquipedia.collect(0 if "--force" in sys.argv else liquipedia.CACHE_TTL,
                                    member_divisions)
            merge_liquipedia(events, lp, roster)
            lp_info = {"generated_at": lp["generated_at"], "team_pages": lp["team_pages"],
                       "matches": len(lp["matches"]), "tournaments": len(lp["tournaments"])}
        except Exception as e:                                  # noqa: BLE001
            print(f"  ! Liquipedia の取得に失敗しました: {e}", file=sys.stderr)

    data = {
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "source": f"{BASE}/members",
        "liquipedia": lp_info,
        "startgg": sg_info,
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
