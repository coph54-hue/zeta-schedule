#!/usr/bin/env python3
"""
start.gg から格闘ゲーム部門の出場情報を取得する。

格闘ゲームの大会は start.gg でエントリーを受け付けるため、
ZETA公式サイトの告知よりも、Liquipedia の出場者一覧よりも先に
「誰がどの大会に登録したか」が分かる。

■ トークンが必要
  start.gg の GraphQL API は認証必須で、公開ページ側には出場者一覧が
  含まれていない(大会の日付までしか入っていない)。
  そのため個人用アクセストークンが要る。取得は無料:

    https://start.gg/admin/profile/developer  ->  Create new token

  取得したら環境変数に入れる:

    export STARTGG_TOKEN=xxxxxxxx

  未設定のときは何もせず空の結果を返すので、パイプライン全体は動く。

■ 使い方

    python3 startgg.py --check     トークンとスキーマの疎通確認
    python3 startgg.py --games     ゲームID(videogameId)を名前から調べる
    python3 startgg.py             出場が見つかった大会を一覧表示

■ レート制限
  start.gg は 60 秒あたり 80 リクエスト、1 リクエストあたり 1000 オブジェクトまで。
  ここでは 0.9 秒間隔に抑えている。
"""

import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

API = "https://api.start.gg/gql/alpha"
JST = timezone(timedelta(hours=9))
CACHE = Path(__file__).with_name(".cache")
OUT = Path(__file__).with_name("startgg.json")

TOKEN = os.environ.get("STARTGG_TOKEN", "").strip()
REQUEST_INTERVAL = 0.9
CACHE_TTL = 6 * 3600

# 探索するタイトルと ZETA の部門。videogame_id は --games で調べられる。
# ID が分からないタイトルは name だけ書いておけば起動時に解決する。
GAMES = {
    "Street Fighter 6":        {"division": "STREET FIGHTER", "id": 43868},
    "Guilty Gear: Strive":     {"division": "GUILTY GEAR",    "id": 33945},
    "Super Smash Bros. Ultimate": {"division": "SUPER SMASH BROS.", "id": 1386},
    "2XKO":                    {"division": "2XKO",           "id": None},
}

# エントリー名は "ZETA | Momochi" のようにチームタグが付くことが多い。
TEAM_TAGS = ["ZETA", "ZETA DIVISION"]

_last_call = 0.0


class StartGGError(RuntimeError):
    pass


def _throttle():
    global _last_call
    wait = _last_call + REQUEST_INTERVAL - time.monotonic()
    if wait > 0:
        time.sleep(wait)
    _last_call = time.monotonic()


def gql(query, variables=None, ttl=CACHE_TTL):
    """GraphQL を叩く。結果は .cache/ に置いて使い回す。"""
    if not TOKEN:
        raise StartGGError("STARTGG_TOKEN が設定されていません")

    import hashlib
    payload = json.dumps({"query": query, "variables": variables or {}},
                         sort_keys=True, ensure_ascii=False)
    CACHE.mkdir(exist_ok=True)
    path = CACHE / f"startgg-{hashlib.sha1(payload.encode()).hexdigest()[:16]}.json"
    if ttl and path.exists() and time.time() - path.stat().st_mtime < ttl:
        return json.loads(path.read_text(encoding="utf-8"))

    _throttle()
    req = urllib.request.Request(
        API,
        data=payload.encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {TOKEN}",
            "Accept": "application/json",
            "User-Agent": "ZetaDivisionScheduleApp/1.0 (personal schedule viewer)",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            body = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "ignore")[:300]
        raise StartGGError(f"HTTP {e.code}: {detail}") from e

    if body.get("errors"):
        raise StartGGError(json.dumps(body["errors"], ensure_ascii=False)[:400])
    if not body.get("data"):
        raise StartGGError(f"想定外の応答: {str(body)[:300]}")

    path.write_text(json.dumps(body), encoding="utf-8")
    return body


# ---------------------------------------------------------------- queries

Q_CHECK = """
query Check {
  currentUser { id }
}
"""

Q_GAMES = """
query Games($name: String!) {
  videogames(query: {filter: {name: $name}, perPage: 8}) {
    nodes { id name displayName }
  }
}
"""

Q_TOURNAMENTS = """
query Upcoming($gameIds: [ID], $after: Timestamp, $before: Timestamp, $page: Int!) {
  tournaments(query: {
    page: $page, perPage: 40,
    filter: {videogameIds: $gameIds, afterDate: $after, beforeDate: $before}
    sortBy: "startAt asc"
  }) {
    pageInfo { totalPages }
    nodes {
      id name slug startAt endAt timezone
      city addrState countryCode
      streams { streamSource streamName }
      events(filter: {videogameId: $gameIds}) {
        id name slug startAt numEntrants
        videogame { id name }
      }
    }
  }
}
"""

Q_ENTRANTS = """
query Entrants($eventId: ID!, $search: String!) {
  event(id: $eventId) {
    id name
    entrants(query: {perPage: 50, filter: {name: $search}}) {
      nodes {
        id name
        participants { gamerTag prefix }
      }
    }
  }
}
"""


# ---------------------------------------------------------------- helpers

def resolve_game_ids(verbose=False):
    """名前から videogameId を引く(ID を書いていないタイトル用)。"""
    for name, meta in GAMES.items():
        if meta.get("id"):
            continue
        try:
            data = gql(Q_GAMES, {"name": name})
        except StartGGError as e:
            print(f"  ! {name}: {e}", file=sys.stderr)
            continue
        nodes = (data["data"].get("videogames") or {}).get("nodes") or []
        exact = next((n for n in nodes
                      if (n.get("displayName") or n["name"]).lower() == name.lower()), None)
        pick = exact or (nodes[0] if nodes else None)
        if pick:
            meta["id"] = int(pick["id"])
            if verbose:
                print(f"    {name} -> videogameId {pick['id']}")
    return GAMES


def matches_zeta(entrant, players):
    """エントリー名が ZETA の選手か判定する。"""
    name = (entrant.get("name") or "")
    if any(re.match(rf"^\s*{re.escape(tag)}\s*\|", name, re.I) for tag in TEAM_TAGS):
        return True
    for p in entrant.get("participants") or []:
        prefix = (p.get("prefix") or "").strip()
        if prefix and prefix.upper() in {t.upper() for t in TEAM_TAGS}:
            return True
        tag = (p.get("gamerTag") or "").strip().lower()
        if tag and tag in {x.lower() for x in players}:
            return True
    return False


def player_names(entrant):
    out = []
    for p in entrant.get("participants") or []:
        tag = (p.get("gamerTag") or "").strip()
        if tag:
            out.append(tag)
    if not out and entrant.get("name"):
        out.append(entrant["name"].split("|")[-1].strip())
    return out


# ---------------------------------------------------------------- collect

def collect(days_ahead=120, ttl=CACHE_TTL, startgg_names=None):
    """
    これから開催される格闘ゲームの大会のうち、ZETA の選手が
    エントリーしているものを返す。

    startgg_names: start.gg 上のゲーマータグ一覧(ZETAの登録名と違う場合の補助)
    """
    if not TOKEN:
        return {"enabled": False, "reason": "STARTGG_TOKEN 未設定", "participation": []}

    resolve_game_ids()
    ids = [m["id"] for m in GAMES.values() if m.get("id")]
    by_id = {m["id"]: m["division"] for m in GAMES.values() if m.get("id")}
    if not ids:
        return {"enabled": False, "reason": "videogameId を解決できませんでした",
                "participation": []}

    now = datetime.now(timezone.utc)
    after = int(now.timestamp())
    before = int((now + timedelta(days=days_ahead)).timestamp())
    names = list(startgg_names or [])

    found, page, pages = [], 1, 1
    while page <= pages:
        data = gql(Q_TOURNAMENTS,
                   {"gameIds": ids, "after": after, "before": before, "page": page}, ttl)
        block = data["data"].get("tournaments") or {}
        pages = min((block.get("pageInfo") or {}).get("totalPages") or 1, 25)
        for t in block.get("nodes") or []:
            for ev in t.get("events") or []:
                vg = (ev.get("videogame") or {}).get("id")
                division = by_id.get(int(vg)) if vg else None
                if not division:
                    continue
                entrants = []
                for tag in TEAM_TAGS:
                    try:
                        res = gql(Q_ENTRANTS, {"eventId": ev["id"], "search": tag}, ttl)
                    except StartGGError as e:
                        print(f"  ! entrants {ev['slug']}: {e}", file=sys.stderr)
                        continue
                    nodes = (((res["data"].get("event") or {}).get("entrants") or {})
                             .get("nodes") or [])
                    entrants += [n for n in nodes if matches_zeta(n, names)]
                if not entrants:
                    continue

                start = datetime.fromtimestamp(t["startAt"], JST) if t.get("startAt") else None
                end = datetime.fromtimestamp(t["endAt"], JST) if t.get("endAt") else start
                streams = [{"url": f"https://www.twitch.tv/{s['streamName']}", "label": "Twitch"}
                           for s in (t.get("streams") or [])
                           if (s.get("streamSource") or "").upper() == "TWITCH" and s.get("streamName")]
                seen, players = set(), []
                for e in entrants:
                    for n in player_names(e):
                        if n.lower() not in seen:
                            seen.add(n.lower())
                            players.append(n)

                found.append({
                    "source": "start.gg",
                    "division": division,
                    "tournament": t["name"],
                    "event": ev["name"],
                    "url": f"https://www.start.gg/{ev['slug']}",
                    "start": start.strftime("%Y-%m-%d") if start else None,
                    "end": end.strftime("%Y-%m-%d") if end else None,
                    "start_time": start.strftime("%H:%M") if start else None,
                    "location": ", ".join(x for x in [t.get("city"), t.get("countryCode")] if x),
                    "players": players,
                    "entrants": len(entrants),
                    "streams": streams,
                })
        page += 1

    return {"enabled": True, "generated_at": datetime.now(JST).isoformat(timespec="seconds"),
            "participation": found}


# ---------------------------------------------------------------- cli

def main():
    if "--check" in sys.argv:
        if not TOKEN:
            print("STARTGG_TOKEN が設定されていません。\n"
                  "  https://start.gg/admin/profile/developer でトークンを作り、\n"
                  "  export STARTGG_TOKEN=xxxx を実行してください。")
            return 1
        try:
            gql(Q_CHECK, ttl=0)
            print("✓ トークン有効")
            resolve_game_ids(verbose=True)
            ids = {n: m["id"] for n, m in GAMES.items()}
            print("✓ videogameId:", json.dumps(ids, ensure_ascii=False))
            data = gql(Q_TOURNAMENTS, {
                "gameIds": [i for i in ids.values() if i],
                "after": int(datetime.now(timezone.utc).timestamp()),
                "before": int((datetime.now(timezone.utc) + timedelta(days=30)).timestamp()),
                "page": 1}, ttl=0)
            n = len((data["data"].get("tournaments") or {}).get("nodes") or [])
            print(f"✓ 今後30日の大会を {n}件 取得できました")
            return 0
        except StartGGError as e:
            print(f"× {e}")
            return 1

    if "--games" in sys.argv:
        resolve_game_ids(verbose=True)
        print(json.dumps({n: m["id"] for n, m in GAMES.items()}, ensure_ascii=False, indent=1))
        return 0

    data = collect(ttl=0 if "--force" in sys.argv else CACHE_TTL)
    if not data.get("enabled"):
        print(f"start.gg は無効です: {data.get('reason')}")
        return 0
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"=> {OUT} ({len(data['participation'])}件)")
    for p in sorted(data["participation"], key=lambda x: x["start"] or ""):
        print(f"  {p['start']}〜{p['end']} [{p['division']}] {p['tournament']} / {p['event']}"
              f"  出場: {', '.join(p['players']) or '?'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
