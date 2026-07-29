/* ZETA DIVISION 試合スケジュール — 画面描画 */

const WD = ["日", "月", "火", "水", "木", "金", "土"];
const state = { data: null, view: "upcoming", showPast: false, q: "" };

const $ = (s) => document.querySelector(s);
const el = (tag, cls, text) => {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  if (text != null) n.textContent = text;
  return n;
};

const todayISO = () => {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
};

const fmtDate = (iso) => {
  const [y, m, d] = iso.split("-").map(Number);
  return `${m}/${d}(${WD[new Date(y, m - 1, d).getDay()]})`;
};

const fmtDateLong = (iso) => {
  const [y, m, d] = iso.split("-").map(Number);
  return `${y}年${m}月${d}日(${WD[new Date(y, m - 1, d).getDay()]})`;
};

const daysFrom = (iso, base) => {
  const a = new Date(iso + "T00:00:00");
  const b = new Date(base + "T00:00:00");
  return Math.round((a - b) / 86400000);
};

const relLabel = (iso, base) => {
  const n = daysFrom(iso, base);
  if (n === 0) return "今日";
  if (n === 1) return "明日";
  if (n === 2) return "明後日";
  return n > 0 ? `${n}日後` : `${-n}日前`;
};

/* ---------------- data helpers ---------------- */

const isAthlete = (m) => /ATHLETE/i.test(m.role);
const isCreator = (m) => /CREATOR/i.test(m.role);
const isStaff = (m) => !isAthlete(m) && !isCreator(m);

const norm = (s) => (s || "").normalize("NFKC").toLowerCase().replace(/\s+/g, "");

/** 選手名の照合（表記ゆれに備えて部分一致も許容する） */
function samePlayer(a, b) {
  const x = norm(a), y = norm(b);
  if (!x || !y) return false;
  if (x === y) return true;
  return (x.length >= 2 && y.length >= 2) && (x.includes(y) || y.includes(x));
}

const firstDate = (e) => e.schedule.length ? e.schedule[0].date : e.published;

/** 期間表記の日程は終了日で判定する */
const endOf = (s) => s.end || s.date;

/** 今日以降の日程が残っていれば「開催予定・開催中」 */
const isUpcoming = (e) => e.schedule.some((s) => endOf(s) >= todayISO());

/** 期間の途中(今日が開始日と終了日の間)か */
const isOngoing = (s) => {
  const t = todayISO();
  return s.end && s.date <= t && s.end >= t;
};

const dateText = (s) => s.end ? `${fmtDate(s.date)}–${fmtDate(s.end)}` : fmtDate(s.date);

/** ZETA の記事タグは「2WINz / Haru / Toshi」のように分割されることがあるため、
 *  部門の登録名に解決して表示する。 */
function resolvePlayers(e) {
  const roster = [];
  state.data.teams
    .filter((t) => e.divisions.includes(t.name))
    .forEach((t) => t.members.forEach((m) => roster.push(m.name)));

  const out = [];
  const unresolved = [];
  e.players.forEach((tag) => {
    const hits = roster.filter((n) => samePlayer(n, tag));
    if (hits.length) hits.forEach((n) => { if (!out.includes(n)) out.push(n); });
    else if (!unresolved.includes(tag)) unresolved.push(tag);
  });
  return out.concat(unresolved);
}

function matchesQuery(e, extra = "") {
  if (!state.q) return true;
  const hay = norm([e.tournament, e.title, e.divisions.join(" "), e.players.join(" "), extra].join(" "));
  return hay.includes(norm(state.q));
}

/* ---------------- rendering pieces ---------------- */

function streamClass(url) {
  if (/twitch\.tv/.test(url)) return "tw";
  if (/youtube\.com|youtu\.be/.test(url)) return "yt";
  return "other";
}

function linksBlock(e) {
  const box = el("div", "links");
  const seen = new Set();
  const add = (node, url) => {
    if (seen.has(url)) return;
    seen.add(url);
    box.appendChild(node);
  };
  const anchor = (cls, text, url) => {
    const a = el("a", cls, text);
    a.href = url; a.target = "_blank"; a.rel = "noopener";
    return a;
  };

  e.streams.forEach((s) =>
    add(anchor(`stream-link ${streamClass(s.url)}`, `▶ ${s.label}`, s.url), s.url));

  // 公式配信が無い大会は、選手個人の配信チャンネルを代替の視聴先として出す
  if (!e.streams.length && e.player_links && e.player_links.length) {
    e.player_links.forEach((p) => {
      p.channels.filter((c) => /twitch|youtube/.test(c.url)).forEach((c) =>
        add(anchor(`stream-link ${streamClass(c.url)}`, `▶ ${p.name} / ${c.label}`, c.url), c.url));
    });
  }

  if (e.liquipedia && e.liquipedia.url) {
    add(anchor("ref-link lp", "Liquipedia", e.liquipedia.url), e.liquipedia.url);
  }

  (e.official || []).forEach((o) => add(anchor("ref-link", o.label, o.url), o.url));

  if (!e.from_liquipedia) {
    add(anchor("ref-link", e.manual ? "情報ソース" : "ZETA公式ニュース", e.source), e.source);
  }
  return box;
}

/** 日程行の見た目: Liquipedia 由来の行を明示し、相違があれば併記する */
function schedRow(e, s, todayStr) {
  const cls = (s.date === todayStr || isOngoing(s)) ? "is-today"
    : (endOf(s) < todayStr ? "is-past" : "");
  const li = el("li", cls);
  li.appendChild(el("span", "sched-date", dateText(s)));
  li.appendChild(el("span", "sched-time" + (s.time ? "" : " tba"),
    s.time ? `${s.time}〜` : (s.end ? "会期" : "時刻未発表")));

  const label = el("span", "sched-label");
  if (s.opponent) {
    const vs = el("strong", "vs", `vs ${s.opponent}`);
    label.appendChild(vs);
    label.appendChild(document.createTextNode(" "));
  }
  label.appendChild(document.createTextNode((s.approx ? "※本文からの推定: " : "") + s.label));

  const conflict = (e.conflicts || []).find((c) => c.date === s.date && c.field !== "period");
  if (conflict) {
    label.appendChild(el("span", "conflict",
      ` ZETA公式サイトの記載は ${conflict.zeta}（Liquipedia の ${conflict.liquipedia} を採用）`));
  }
  if (s.source === "liquipedia") label.appendChild(el("span", "src-tag", "Liquipedia"));
  li.appendChild(label);
  return li;
}

function statusBadge(e) {
  const t = todayISO();
  if (e.schedule.some((s) => s.date === t)) return el("span", "badge badge-live", "本日開催");
  if (e.schedule.some(isOngoing)) return el("span", "badge badge-live", "開催中");
  if (isUpcoming(e)) {
    const next = e.schedule.filter((s) => endOf(s) >= t)[0];
    return el("span", "badge badge-soon", relLabel(next.date, t));
  }
  return el("span", "badge badge-done", "終了");
}

function eventCard(e, { showDivision = false } = {}) {
  const card = el("article", "event" + (isUpcoming(e) ? "" : " is-past"));

  const top = el("div", "event-top");
  const h = el("h4", "event-title");
  const a = el("a", null, e.tournament);
  a.href = e.source; a.target = "_blank"; a.rel = "noopener";
  h.appendChild(a);
  top.appendChild(h);
  if (showDivision) e.divisions.forEach((d) => top.appendChild(el("span", "badge badge-div", d)));
  top.appendChild(statusBadge(e));
  if (e.manual) top.appendChild(el("span", "badge badge-manual", "外部ソース"));
  if (e.from_liquipedia) top.appendChild(el("span", "badge badge-lp", "Liquipedia"));
  else if (e.liquipedia) top.appendChild(el("span", "badge badge-lp", "Liquipedia照合済"));
  card.appendChild(top);

  const players = resolvePlayers(e);
  if (players.length) {
    card.appendChild(el("p", "event-players", "出場: " + players.join(", ")));
  }

  const ul = el("ul", "sched");
  const t = todayISO();
  const rows = state.showPast ? e.schedule : e.schedule.filter((s) => endOf(s) >= t);
  (rows.length ? rows : e.schedule).forEach((s) => ul.appendChild(schedRow(e, s, t)));
  card.appendChild(ul);

  const period = (e.conflicts || []).find((c) => c.field === "period");
  if (period) {
    card.appendChild(el("p", "event-note",
      `※ 会期は Liquipedia の ${period.liquipedia} を採用（ZETA公式サイトの記載は ${period.zeta}）`));
  }
  if (e.note) card.appendChild(el("p", "event-note", "※ " + e.note));

  card.appendChild(linksBlock(e));
  if (!e.streams.length && !(e.player_links || []).length) {
    card.appendChild(el("p", "no-stream", "公式配信URLは未発表です（公式情報のリンクをご確認ください）。"));
  }
  return card;
}

/* ---------------- views ---------------- */

function visibleEvents() {
  return state.data.events.filter((e) => (state.showPast || isUpcoming(e)) && matchesQuery(e));
}

/** 直近の試合: 全部門を日付順に並べる */
function renderUpcoming(root) {
  const t = todayISO();
  const byDay = new Map();

  visibleEvents().forEach((e) => {
    e.schedule.forEach((s) => {
      if (!state.showPast && endOf(s) < t) return;
      // 開催中の期間は当日の欄にも出す
      const day = (!state.showPast && isOngoing(s)) ? t : s.date;
      if (!byDay.has(day)) byDay.set(day, []);
      byDay.get(day).push({ e, s });
    });
  });

  const days = [...byDay.keys()].sort();
  if (!days.length) {
    root.appendChild(el("p", "empty", "表示できる試合日程がありません。"));
    return;
  }

  days.forEach((day) => {
    const g = el("section", "day-group");
    const head = el("div", "day-head" + (day === t ? " today" : ""));
    head.appendChild(el("span", "day-date", fmtDateLong(day)));
    head.appendChild(el("span", "day-rel", relLabel(day, t)));
    g.appendChild(head);

    byDay.get(day)
      .sort((a, b) => (a.s.time || "99:99").localeCompare(b.s.time || "99:99"))
      .forEach(({ e, s }) => {
        const row = el("div", "row");
        row.appendChild(el("div", "row-time" + (s.time ? "" : " tba"),
          s.time || (s.end ? `会期 ${dateText(s)}` : "時刻未発表")));
        const main = el("div", "row-main");
        main.appendChild(el("div", "row-div", e.divisions.join(" / ")));
        const title = el("div", "row-title");
        const a = el("a", null, e.tournament);
        a.href = e.source; a.target = "_blank"; a.rel = "noopener";
        title.appendChild(a);
        if (e.manual) title.appendChild(el("span", "badge badge-manual", " 外部ソース"));
        if (e.liquipedia) title.appendChild(el("span", "badge badge-lp",
          e.from_liquipedia ? " Liquipedia" : " Liquipedia照合済"));
        main.appendChild(title);
        if (s.opponent) main.appendChild(el("div", "row-vs", `vs ${s.opponent}`));
        main.appendChild(el("div", "row-sub", (s.approx ? "※本文からの推定: " : "") + s.label));
        const cf = (e.conflicts || []).find((c) => c.date === s.date && c.field !== "period");
        if (cf) main.appendChild(el("div", "row-sub conflict",
          `ZETA公式サイトの記載は ${cf.zeta}（Liquipedia の ${cf.liquipedia} を採用）`));
        const players = resolvePlayers(e);
        if (players.length) main.appendChild(el("div", "row-sub", "出場: " + players.join(", ")));
        row.appendChild(main);
        row.appendChild(linksBlock(e));
        g.appendChild(row);
      });

    root.appendChild(g);
  });
}

/** チーム競技: 部門ごとにまとめる */
function renderTeams(root) {
  const teams = state.data.teams.filter((t) => t.kind === "team");
  let shown = 0;

  teams.forEach((team) => {
    const events = visibleEvents()
      .filter((e) => e.divisions.includes(team.name))
      .sort((a, b) => firstDate(b).localeCompare(firstDate(a)));

    const roster = team.members.filter(isAthlete);
    const staff = team.members.filter(isStaff);
    const nameHit = norm(team.name).includes(norm(state.q)) ||
      roster.some((m) => norm(m.name).includes(norm(state.q)));
    if (!events.length && !(state.q && nameHit)) {
      if (!events.length && state.q) return;
    }

    const sec = el("section", "division");
    const head = el("div", "division-head");
    head.appendChild(el("h3", "division-name", team.name));
    head.appendChild(el("span", "division-roster",
      `選手 ${roster.length}名: ${roster.map((m) => m.name).join(", ") || "—"}`));
    sec.appendChild(head);

    const body = el("div", "division-body");
    if (events.length) {
      events.forEach((e) => body.appendChild(eventCard(e)));
    } else {
      body.appendChild(el("p", "empty", state.showPast
        ? "この部門の大会情報はありません。"
        : "現在、開催予定の大会はありません。"));
    }

    if (staff.length) {
      const d = el("details", "staff");
      d.appendChild(el("summary", null, `スタッフ ${staff.length}名`));
      d.appendChild(el("p", "event-players",
        staff.map((m) => `${m.name}（${m.role}）`).join(" / ")));
      body.appendChild(d);
    }

    sec.appendChild(body);
    root.appendChild(sec);
    shown++;
  });

  if (!shown) root.appendChild(el("p", "empty", "該当する部門がありません。"));
}

/** 個人競技: 部門の中で選手ごとにまとめる */
function renderSolo(root) {
  const teams = state.data.teams.filter((t) => t.kind === "individual");
  let shown = 0;

  teams.forEach((team) => {
    const divEvents = visibleEvents().filter((e) => e.divisions.includes(team.name));
    const athletes = team.members.filter(isAthlete);
    const staff = team.members.filter(isStaff);

    // 選手タグが無い大会は部門全体の予定として別枠に出す
    const orphan = divEvents.filter((e) => !e.players.length ||
      !e.players.some((p) => team.members.some((m) => samePlayer(m.name, p))));

    // 記事の部門タグが漏れていることがあるので、選手名タグが完全一致する大会も拾う
    const exact = (m) => visibleEvents().filter((e) =>
      !e.divisions.includes(team.name) && e.players.some((p) => norm(p) === norm(m.name)));

    const perPlayer = athletes.map((m) => ({
      member: m,
      events: divEvents
        .filter((e) => e.players.some((p) => samePlayer(m.name, p)))
        .concat(exact(m))
        .sort((a, b) => firstDate(b).localeCompare(firstDate(a))),
    }));

    const anything = perPlayer.some((p) => p.events.length) || orphan.length;
    if (state.q && !anything && !norm(team.name).includes(norm(state.q))) return;

    const sec = el("section", "division");
    const head = el("div", "division-head");
    head.appendChild(el("h3", "division-name", team.name));
    head.appendChild(el("span", "division-roster", `選手 ${athletes.length}名`));
    sec.appendChild(head);

    const body = el("div", "division-body");

    perPlayer.forEach(({ member, events }) => {
      if (state.q && !events.length && !norm(member.name).includes(norm(state.q))) return;
      const p = el("div", "player");
      const ph = el("div", "player-head");
      if (member.image) {
        const img = el("img", "player-avatar");
        img.src = member.image;
        img.alt = member.name;
        img.loading = "lazy";
        ph.appendChild(img);
      }
      const link = el("a", "player-name", member.name);
      link.href = member.url; link.target = "_blank"; link.rel = "noopener";
      link.style.textDecoration = "none";
      ph.appendChild(link);
      ph.appendChild(el("span", "player-role", member.role));
      p.appendChild(ph);

      if (events.length) {
        events.forEach((e) => p.appendChild(
          eventCard(e, { showDivision: !e.divisions.includes(team.name) })));
      } else {
        p.appendChild(el("p", "empty", state.showPast
          ? "大会情報はありません。" : "現在、開催予定の大会はありません。"));
      }
      body.appendChild(p);
    });

    if (orphan.length) {
      const p = el("div", "player");
      const ph = el("div", "player-head");
      ph.appendChild(el("span", "player-name", "部門全体 / 出場選手の記載なし"));
      p.appendChild(ph);
      orphan.forEach((e) => p.appendChild(eventCard(e)));
      body.appendChild(p);
    }

    if (staff.length) {
      const d = el("details", "staff");
      d.appendChild(el("summary", null, `スタッフ ${staff.length}名`));
      staff.forEach((m) => {
        const events = divEvents.filter((e) => e.players.some((x) => samePlayer(m.name, x)));
        const line = el("p", "event-players",
          `${m.name}（${m.role}）` + (events.length ? " — " + events.map((e) => e.tournament).join(" / ") : ""));
        d.appendChild(line);
      });
      body.appendChild(d);
    }

    sec.appendChild(body);
    root.appendChild(sec);
    shown++;
  });

  if (!shown) root.appendChild(el("p", "empty", "該当する部門がありません。"));
}

/* ---------------- boot ---------------- */

function render() {
  const root = $("#app");
  root.innerHTML = "";
  if (!state.data) return;
  if (state.view === "upcoming") renderUpcoming(root);
  else if (state.view === "team") renderTeams(root);
  else renderSolo(root);
}

async function load() {
  // data.json は scrape.py が ZETA公式サイト + 手動補完 + Liquipedia を
  // 突き合わせたうえで書き出したもの。
  // ビルド版(dist/)では build.py が同じ内容を HTML に埋め込むので fetch しない。
  const inline = document.getElementById("bootstrap-data");
  const main = inline
    ? JSON.parse(inline.textContent)
    : await fetch("data.json").then((r) => r.json());

  main.events.forEach((e) => {
    e.schedule = (e.schedule || []).map((s) => Object.assign({ end: null, approx: false }, s));
    e.schedule.sort((a, b) =>
      a.date.localeCompare(b.date) || (a.time || "99:99").localeCompare(b.time || "99:99"));
  });

  state.data = main;

  const gen = new Date(main.generated_at);
  $("#generated").textContent =
    `データ取得: ${gen.getFullYear()}/${gen.getMonth() + 1}/${gen.getDate()} ${String(gen.getHours()).padStart(2, "0")}:${String(gen.getMinutes()).padStart(2, "0")}`;

  const nConflict = main.events.reduce((n, e) => n + (e.conflicts || []).length, 0);
  if (main.liquipedia) {
    $("#lp-status").textContent = nConflict
      ? `Liquipedia 照合済 — 相違 ${nConflict}件は Liquipedia を採用`
      : "Liquipedia 照合済 — 相違なし";
    $("#lp-status").hidden = false;
  }

  render();
}

$("#tabs").addEventListener("click", (ev) => {
  const b = ev.target.closest(".tab");
  if (!b) return;
  document.querySelectorAll(".tab").forEach((t) => t.classList.toggle("is-active", t === b));
  state.view = b.dataset.view;
  render();
});

$("#showPast").addEventListener("change", (ev) => {
  state.showPast = ev.target.checked;
  render();
});

let timer;
$("#search").addEventListener("input", (ev) => {
  clearTimeout(timer);
  timer = setTimeout(() => { state.q = ev.target.value.trim(); render(); }, 150);
});

load().catch((err) => {
  $("#app").innerHTML = "";
  $("#app").appendChild(el("p", "empty",
    "データの読み込みに失敗しました。python3 scrape.py を実行して data.json を生成し、HTTP サーバー経由で開いてください。 " + err));
});
