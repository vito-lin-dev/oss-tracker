// OSS roadmap dashboard：只讀 data/*.json，不呼叫任何 API。
// 所有文字都用 textContent 放進 DOM，PR 標題等外部字串不會被當成 HTML。

const TZ = "Asia/Taipei";
const STALE_HOURS = 36;
// 專案顏色固定跟著專案，不隨篩選或排序改變。
const PROJECT_COLOR = {
  lmcache: "var(--series-1)",
  "llm-d-router": "var(--series-2)",
  vllm: "var(--series-3)",
  nvsentinel: "var(--series-4)",
};
const STATUS = {
  on_track: { text: "正常", tone: "good" },
  done: { text: "完成", tone: "good" },
  behind: { text: "稍慢", tone: "warning" },
  off_track: { text: "落後", tone: "critical" },
  open: { text: "未完成", tone: "" },
  upcoming: { text: "未開始", tone: "" },
  unknown: { text: "無法判定", tone: "" },
};

// ---- 小工具 ----

function el(tag, attrs = {}, children = []) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (value === undefined || value === null) continue;
    if (key === "text") node.textContent = value;
    else if (key === "class") node.className = value;
    else if (key === "style") node.style.cssText = value;
    else node.setAttribute(key, value);
  }
  for (const child of [].concat(children)) {
    if (child === null || child === undefined) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}

function svg(tag, attrs = {}) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
  return node;
}

function statusBadge(status) {
  const info = STATUS[status] || STATUS.unknown;
  return el("span", { class: `status ${info.tone}`, text: info.text });
}

function link(text, url) {
  return el("a", { href: url, text, target: "_blank", rel: "noopener" });
}

function formatTaipei(iso) {
  return new Intl.DateTimeFormat("zh-TW", {
    timeZone: TZ, year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hour12: false,
  }).format(new Date(iso));
}

function table(headers, rows) {
  const head = el("tr", {}, headers.map((h) => el("th", { class: h.num ? "num" : null, text: h.label })));
  const body = rows.map((cells) =>
    el("tr", {}, cells.map((cell, i) => el("td", { class: headers[i].num ? "num" : null, "data-label": headers[i].label }, [cell])))
  );
  return el("table", {}, [el("thead", {}, head), el("tbody", {}, body)]);
}

function select(labelText, options, onChange) {
  const control = el("select", {}, options.map(([value, text]) => el("option", { value, text })));
  control.addEventListener("change", () => onChange(control.value));
  return el("label", {}, [labelText || null, control]);
}

async function loadJSON(path, fallback) {
  try {
    const response = await fetch(path, { cache: "no-store" });
    if (!response.ok) return fallback;
    return await response.json();
  } catch {
    return fallback;
  }
}

// ---- 共用元件 ----

// 人工項目：在週 Issue 勾選後，下一次同步（約一分鐘）就會顯示 ✓。
function manualItem(item) {
  const { text, done } = typeof item === "string" ? { text: item, done: false } : item;
  return el("li", {}, [
    el("span", { class: `mark ${done ? "ok" : ""}`, text: done ? "✓" : "☐", "aria-label": done ? "已勾選" : "人工項目，未勾選" }),
    el("span", { text }),
  ]);
}

const PR_METRICS = ["merged", "merged_in_target", "features", "prs_resolved"];
const short = (repo) => repo.split("/")[1];

function targetRatio(t) {
  if ("target" in t) return Math.min(1, t.value / t.target);
  return t.value === true ? 1 : 0;
}

// 一項目標一列：名稱、現在 / 目標、狀態、進度條（黑線 = 現在應到的位置）。
function targetRow(t, required) {
  const tone = (STATUS[t.status] || {}).tone || "";
  const label = el("div", { class: "label", title: required && t.on_fail ? `季末沒達成：${t.on_fail}` : null },
    [t.label, required ? el("span", { class: "badge", text: "必達" }) : null]);
  if (!("target" in t)) {
    const rest = t.value === false && t.detail.length ? el("div", { class: "detail", text: `剩 ${t.detail.map((n) => `#${n}`).join(" ")}` }) : null;
    return el("div", { class: "target" }, [label, el("div", { class: "value" }), statusBadge(t.status), rest]);
  }
  const should = Math.min(t.target, Math.floor(t.expected));
  return el("div", { class: "target" }, [
    label,
    el("div", { class: "value" }, [el("strong", { text: t.value }), ` / ${t.target}`]),
    statusBadge(t.status),
    el("div", { class: "meter", role: "img", "aria-label": `${t.value} / ${t.target}，應到 ${should}`, title: `現在應到 ${should}` }, [
      el("div", { class: "fill", style: `width:${targetRatio(t) * 100}%; background: var(--${tone || "neutral"})` }),
      t.status === "upcoming" ? null : el("div", { class: "expected", style: `left: calc(${Math.min(100, (t.expected / t.target) * 100)}% - 1px)` }),
    ]),
  ]);
}

// 專案數字卡：一個大數字加兩個小數字。
function numberTile(name, url, big, bigLabel, smalls, color) {
  return el("div", { class: "tile" }, [
    el("div", { class: "name" }, [el("i", { class: "dot", style: `background:${color || "var(--neutral)"}` }), link(name, url)]),
    el("div", { class: "big" }, [el("strong", { text: big }), el("span", { text: ` ${bigLabel}` })]),
    el("div", { class: "smalls" }, smalls.map(([label, value]) => el("span", {}, [label, " ", el("b", { text: value })]))),
  ]);
}

// 圓環：藍色 = 目標完成，外圈刻度 = 時間已過。
function ring(done, time) {
  const size = 148, r = 60, c = 2 * Math.PI * r, mid = size / 2;
  const root = svg("svg", { viewBox: `0 0 ${size} ${size}`, role: "img", "aria-label": `目標完成 ${done}%，時間已過 ${time}%` });
  root.append(svg("circle", { cx: mid, cy: mid, r, fill: "none", stroke: "var(--track)", "stroke-width": 12 }));
  root.append(svg("circle", {
    cx: mid, cy: mid, r, fill: "none", stroke: "var(--series-1)", "stroke-width": 12, "stroke-linecap": "round",
    "stroke-dasharray": `${(c * done) / 100} ${c}`, transform: `rotate(-90 ${mid} ${mid})`,
  }));
  root.append(svg("line", { x1: mid, y1: mid - r - 9, x2: mid, y2: mid - r + 9, stroke: "var(--text)", "stroke-width": 3, "stroke-linecap": "round", transform: `rotate(${time * 3.6} ${mid} ${mid})` }));
  const number = svg("text", { x: mid, y: mid + 4, "text-anchor": "middle", class: "ring-number" });
  number.textContent = `${done}%`;
  const caption = svg("text", { x: mid, y: mid + 26, "text-anchor": "middle", class: "ring-caption" });
  caption.textContent = "目標完成";
  root.append(number, caption);
  return el("div", { class: "ring" }, [root, el("div", { class: "ring-time" }, [el("i", {}), `時間已過 ${time}%`])]);
}

// ---- 總覽 ----

function renderHeader(summary) {
  document.getElementById("meta").textContent =
    `${summary.period.start.slice(0, 7)} – ${summary.period.end.slice(0, 7)} · 更新 ${formatTaipei(summary.generated_at).slice(5)}`;
  const banners = document.getElementById("banners");
  const ageHours = (Date.now() - new Date(summary.generated_at)) / 36e5;
  if (ageHours > STALE_HOURS) {
    banners.append(el("div", { class: "banner", text: `資料已 ${Math.round(ageHours)} 小時沒更新，請檢查 tracker workflow。` }));
  }
  if (summary.token_expiration) {
    const daysLeft = Math.floor((new Date(summary.token_expiration.slice(0, 10)) - Date.now()) / 864e5);
    if (daysLeft <= 30) banners.append(el("div", { class: "banner", text: `TRACKER_TOKEN 剩 ${daysLeft} 天到期。` }));
  }
}

function quarterTargets(summary) {
  const q = summary.quarter;
  if (!q) return [];
  return [...q.gates.map((t) => ({ t, required: true })), ...q.milestones.map((t) => ({ t, required: false }))];
}

function renderOverview(summary) {
  const q = summary.quarter;
  const all = quarterTargets(summary);
  if (q) {
    const done = Math.round((all.reduce((sum, x) => sum + targetRatio(x.t), 0) / Math.max(1, all.length)) * 100);
    document.getElementById("ring").replaceChildren(ring(done, Math.round(q.fraction * 100)));
    document.getElementById("quarter-title").textContent = `${q.id} · 第 ${q.week_number} 週`;
    const count = (statuses) => all.filter((x) => statuses.includes(x.t.status)).length;
    const chip = (tone, text, n) => el("span", { class: `chip ${tone}` }, [el("b", { text: n }), ` ${text}`]);
    document.getElementById("counts").replaceChildren(
      chip("good", "完成", count(["done"])),
      chip("good", "正常", count(["on_track"])),
      chip("critical", "落後", count(["behind", "off_track"])),
      chip("", "未完成", count(["open", "unknown"])),
    );
    document.getElementById("must").replaceChildren(...all.filter((x) => x.required).map((x) => targetRow(x.t, true)));
  } else {
    document.getElementById("quarter-title").textContent = "今天不在任何季度內";
  }

  const tiles = Object.entries(summary.projects).filter(([, p]) => p.role !== "auxiliary").map(([key, p]) => {
    const tile = numberTile(p.name, `https://github.com/${p.repo}`, p.merged, "merged",
      [["審查中", p.open], ["review", p.reviews]], PROJECT_COLOR[key]);
    if (p.role === "maintainer" || p.owner !== null) {
      const listed = p.owner === true;
      tile.append(el("div", { class: `status ${listed ? "good" : ""}`, title: p.goal, text: listed ? "已列入名單" : p.owner === false ? "尚未列入名單" : "名單讀不到" }));
    }
    return tile;
  });
  document.getElementById("projects").replaceChildren(...tiles);

  const items = [];
  for (const p of Object.values(summary.projects)) {
    const name = short(p.repo);
    for (const w of p.waiting) items.push(el("li", {}, [link(`${name}#${w.number}`, w.url), ` ${w.kind === "review_request" ? "請你 review" : `${w.who} 等你回覆`}`]));
    for (const i of p.stale_claims) items.push(el("li", {}, [link(`${name}#${i.number}`, i.url), ` 認領 ${i.days} 天沒 PR`]));
    for (const r of p.pending_reviews) items.push(el("li", {}, [link(`${name}#${r.number}`, r.url), " 空白 approve 待確認"]));
    for (const pr of p.unclassified || []) items.push(el("li", {}, [link(`${name}#${pr.number}`, pr.url), " 是否算 feature？"]));
  }
  document.getElementById("todo-count").textContent = items.length;
  document.getElementById("todo").replaceChildren(...(items.length ? items : [el("li", { class: "empty", text: "沒有" })]));
}

// ---- 目標：年 / 季 / 週 ----

// 同一層級的目標依專案分組，每組一張卡。
function groupByProject(summary, targets) {
  const cards = [];
  for (const [key, p] of Object.entries(summary.projects)) {
    const mine = targets.filter((t) => t.project === key);
    if (!mine.length) continue;
    const done = mine.filter((t) => t.status === "done").length;
    cards.push(el("section", {}, [
      el("h2", { class: "group-title" }, [
        el("i", { class: "dot", style: `background:${PROJECT_COLOR[key] || "var(--neutral)"}` }),
        p.name,
        el("span", { class: "pill", text: `${done}/${mine.length}` }),
      ]),
      el("div", { class: "targets" }, mine.map((t) => targetRow(t, t.required))),
    ]));
  }
  return cards;
}

function weekCard(title, sub, items) {
  return el("section", {}, [
    el("h2", {}, [title, el("span", { class: "sub-date", text: ` ${sub}` })]),
    el("ul", { class: "check" }, items),
  ]);
}

function renderGoals(summary) {
  const current = (summary.roadmap.find((q) => q.state === "current") || summary.roadmap[0] || {}).id;
  const state = { level: "quarter", quarter: current };
  const levels = [["year", "年"], ["quarter", "季"], ["week", "週"]];
  const bar = document.getElementById("goal-levels");
  const body = document.getElementById("goal-body");

  function draw() {
    bar.replaceChildren(...levels.map(([value, text]) => {
      const button = el("button", { "aria-pressed": String(state.level === value), text: `${text}目標` });
      button.addEventListener("click", () => { state.level = value; draw(); });
      return button;
    }));

    if (state.level === "year") {
      const done = summary.annual.filter((t) => t.status === "done").length;
      body.replaceChildren(
        el("p", { class: "caption", text: `${summary.period.start} – ${summary.period.end} · 完成 ${done}/${summary.annual.length}` }),
        ...groupByProject(summary, summary.annual),
      );
    }

    if (state.level === "quarter") {
      const quarter = summary.roadmap.find((q) => q.id === state.quarter);
      const chips = el("div", { class: "seg small" }, summary.roadmap.map((q) => {
        const button = el("button", { "aria-pressed": String(q.id === state.quarter), text: q.state === "current" ? `${q.id} 本季` : q.id });
        button.addEventListener("click", () => { state.quarter = q.id; draw(); });
        return button;
      }));
      const done = quarter.targets.filter((t) => t.status === "done").length;
      body.replaceChildren(
        chips,
        el("p", { class: "caption", text: `${quarter.start} – ${quarter.end} · 完成 ${done}/${quarter.targets.length}` }),
        ...groupByProject(summary, quarter.targets),
      );
    }

    if (state.level === "week") {
      const w = summary.week;
      const items = [
        ...w.auto.map((i) => el("li", {}, [
          el("span", { class: `mark ${i.ok ? "ok" : ""}`, text: i.ok ? "✓" : "○" }),
          el("span", {}, [i.text, el("span", { class: "detail", text: ` ${i.note}` })]),
        ])),
        ...w.manual.map(manualItem),
      ];
      const manualDone = w.manual.filter((m) => m.done).length;
      const done = w.auto.filter((i) => i.ok).length + manualDone;
      const cards = [weekCard(`本週 ${w.label || w.id}`, `${w.start.slice(5)} – ${w.end.slice(5)} · 完成 ${done}/${w.auto.length + w.manual.length}`,
        items.length ? items : [el("li", { class: "empty", text: "這週沒有排目標" })])];
      if (w.issue_url) cards[0].append(el("p", { id: "week-link" }, [link("到週 Issue 勾選 ☐ 項目 →", w.issue_url)]));
      for (const next of summary.upcoming_weeks) {
        cards.push(weekCard(next.label || next.id, `${next.start.slice(5)} – ${next.end.slice(5)}${next.reduced ? " · 降載" : ""}`,
          next.items.map((text) => el("li", {}, [el("span", { class: "mark", text: "·" }), el("span", { text })]))));
      }
      body.replaceChildren(el("p", { class: "caption", text: "✓ 已完成　○ 程式會自動判定　☐ 要自己勾" }), ...cards);
    }
  }
  draw();
}

// ---- PR ----

function historySeries(summary, history, metric) {
  const keys = Object.keys(PROJECT_COLOR).filter((k) => summary.projects[k]);
  return keys.map((k) => ({ name: summary.projects[k].name, color: PROJECT_COLOR[k], values: history.map((row) => (row[k] ? row[k][metric] : 0)) }));
}

function fillTargets(id, rows) {
  document.getElementById(id).replaceChildren(...(rows.length ? rows : [el("p", { class: "empty", text: "本季沒有這類目標" })]));
}

function renderPR(summary) {
  const all = quarterTargets(summary);
  fillTargets("targets-pr", all.filter((x) => PR_METRICS.includes(x.t.metric)).map((x) => targetRow(x.t, x.required)));

  const monthly = (now, target) => (target === undefined ? `${now}` : `${now}/${target}`);
  document.getElementById("pr-tiles").replaceChildren(...Object.entries(summary.projects).map(([key, p]) =>
    numberTile(p.name, `https://github.com/${p.repo}/pulls?q=is%3Apr+author%3A${summary_user(summary)}`, p.merged, "merged",
      [["審查中", p.open], ["本月", monthly(p.month.merged, p.month.targets.merged)]], PROJECT_COLOR[key])));

  const router = summary.projects["llm-d-router"];
  if (router && router.target_dirs) {
    document.getElementById("dirs").replaceChildren(...Object.entries(router.target_dirs).map(([key, info]) => {
      const open = router.prs.filter((pr) => pr.dirs.includes(key) && (pr.state === "OPEN" || pr.state === "DRAFT")).length;
      return el("div", { class: "tile" }, [
        el("div", { class: "name", text: `${key} · ${info.label}` }),
        el("div", { class: "big" }, [el("strong", { text: info.code.length }), el("span", { text: " merged" })]),
        el("div", { class: "smalls" }, [el("span", {}, ["進行中 ", el("b", { text: open })]), el("span", {}, ["只改文件 ", el("b", { text: info.docs.length })])]),
      ]);
    }));
  }

  const rows = Object.entries(summary.projects).flatMap(([key, p]) => p.prs.map((pr) => ({ ...pr, key, project: p.name })));
  const filter = { project: "", state: "", dir: "" };
  const stateText = { OPEN: "審查中", DRAFT: "draft", MERGED: "merged", CLOSED: "關閉" };
  const draw = () => {
    const shown = rows
      .filter((pr) => !filter.project || pr.key === filter.project)
      .filter((pr) => !filter.state || pr.state === filter.state)
      .filter((pr) => !filter.dir || pr.dirs.includes(filter.dir) || pr.docs_dirs.includes(filter.dir))
      .map((pr) => [pr.project, link(`#${pr.number}`, pr.url), pr.title, stateText[pr.state] || pr.state, (pr.merged || pr.created).slice(5),
        pr.dirs.concat(pr.docs_dirs.map((d) => `${d} 文件`)).join(" ")]);
    document.getElementById("prs").replaceChildren(
      table([{ label: "專案" }, { label: "PR" }, { label: "標題" }, { label: "狀態" }, { label: "日期" }, { label: "候選" }], shown),
      el("div", { class: "count", text: `${shown.length} 筆` }),
    );
  };
  const projectOptions = [["", "全部專案"], ...Object.entries(summary.projects).map(([k, p]) => [k, p.name])];
  document.getElementById("pr-filters").replaceChildren(
    select("", projectOptions, (v) => { filter.project = v; draw(); }),
    select("", [["", "全部狀態"], ["OPEN", "審查中"], ["DRAFT", "draft"], ["MERGED", "merged"], ["CLOSED", "關閉"]], (v) => { filter.state = v; draw(); }),
    select("", [["", "全部候選"], ["A", "候選 A"], ["B", "候選 B"], ["C", "候選 C"]], (v) => { filter.dir = v; draw(); }),
  );
  draw();
}

function summary_user(summary) {
  return (summary.week.issue_url || "").split("/")[3] || "vito-lin-dev";
}

// ---- Review ----

// 「已結案」= PR 已 merge 或關閉，這種才算進 vLLM reviewer 門檻的 reviewed PR。
function reviewState(r) {
  if (r.pending) return "待確認";
  const parts = [r.resolved ? "已結案" : "進行中"];
  if (r.focus) parts.push("領域內");
  return parts.join(" · ");
}

function renderReview(summary) {
  const all = quarterTargets(summary);
  fillTargets("targets-review", all.filter((x) => ["reviews", "reviews_resolved"].includes(x.t.metric)).map((x) => targetRow(x.t, x.required)));

  const monthly = (now, target) => (target === undefined ? `${now}` : `${now}/${target}`);
  document.getElementById("review-tiles").replaceChildren(...Object.entries(summary.projects).filter(([, p]) => p.role !== "auxiliary").map(([key, p]) =>
    numberTile(p.name, `https://github.com/${p.repo}/pulls?q=is%3Apr+reviewed-by%3A${summary_user(summary)}`, p.reviews, "則",
      [["本月", monthly(p.month.reviews, p.month.targets.reviews)], ["已結案", p.reviews_resolved ?? 0], ["待確認", p.pending_reviews.length]], PROJECT_COLOR[key])));

  const rows = Object.entries(summary.projects).flatMap(([key, p]) => p.review_list.map((r) => ({ ...r, key, project: p.name })));
  const filter = { project: "", kind: "" };
  const draw = () => {
    const shown = rows
      .filter((r) => !filter.project || r.key === filter.project)
      .filter((r) => !filter.kind || (filter.kind === "pending") === r.pending)
      .sort((a, b) => b.date.localeCompare(a.date))
      .map((r) => [r.project, link(`#${r.number}`, r.url), r.title, r.date.slice(5), reviewState(r)]);
    document.getElementById("reviews").replaceChildren(
      shown.length ? table([{ label: "專案" }, { label: "PR" }, { label: "標題" }, { label: "日期" }, { label: "狀態" }], shown) : el("p", { class: "empty", text: "還沒有 review" }),
      el("div", { class: "count", text: `${shown.length} 筆` }),
    );
  };
  const projectOptions = [["", "全部專案"], ...Object.entries(summary.projects).map(([k, p]) => [k, p.name])];
  document.getElementById("review-filters").replaceChildren(
    select("", projectOptions, (v) => { filter.project = v; draw(); }),
    select("", [["", "全部狀態"], ["counted", "計入"], ["pending", "待確認"]], (v) => { filter.kind = v; draw(); }),
  );
  draw();
}

// 折線圖：2px 線、終點標籤、圖例、十字準線加 tooltip。
function lineChart(container, title, series, dates) {
  container.replaceChildren(el("h3", { text: title }));
  if (!dates.length) {
    container.append(el("p", { class: "empty", text: "還沒有資料。" }));
    return;
  }
  const W = Math.max(320, container.clientWidth || 480), H = 240, left = 36, right = 96, top = 12, bottom = 28;
  const plotW = W - left - right, plotH = H - top - bottom;
  const maxValue = Math.max(1, ...series.flatMap((s) => s.values));
  const step = maxValue <= 5 ? 1 : maxValue <= 20 ? 5 : maxValue <= 50 ? 10 : 20;
  const yMax = Math.ceil(maxValue / step) * step;
  const x = (i) => left + (dates.length === 1 ? plotW / 2 : (i / (dates.length - 1)) * plotW);
  const y = (v) => top + plotH - (v / yMax) * plotH;

  const root = svg("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": title });
  for (let v = 0; v <= yMax; v += step) {
    root.append(svg("line", { x1: left, x2: left + plotW, y1: y(v), y2: y(v), stroke: v === 0 ? "var(--axis)" : "var(--grid)", "stroke-width": 1 }));
    const tick = svg("text", { x: left - 8, y: y(v) + 4, "text-anchor": "end" });
    tick.textContent = v;
    root.append(tick);
  }
  for (const i of [0, dates.length - 1]) {
    const label = svg("text", { x: x(i), y: H - 8, "text-anchor": dates.length === 1 ? "middle" : i === 0 ? "start" : "end" });
    label.textContent = dates[i].slice(5);
    root.append(label);
  }
  for (const s of series) {
    const points = s.values.map((v, i) => `${x(i)},${y(v)}`).join(" ");
    root.append(svg("polyline", { points, fill: "none", stroke: s.color, "stroke-width": 2, "stroke-linejoin": "round", "stroke-linecap": "round" }));
    const last = s.values.length - 1;
    root.append(svg("circle", { cx: x(last), cy: y(s.values[last]), r: 4, fill: s.color, stroke: "var(--surface)", "stroke-width": 2 }));
  }
  // 終點標籤：先由上往下推開避免重疊，超出底部的再由下往上推回來。
  const gap = 14, bottomLimit = H - 4;
  const ends = series.map((s) => ({ s, value: s.values[s.values.length - 1], y: y(s.values[s.values.length - 1]) + 4 })).sort((a, b) => a.y - b.y);
  for (let i = 1; i < ends.length; i++) ends[i].y = Math.max(ends[i].y, ends[i - 1].y + gap);
  if (ends.length) ends[ends.length - 1].y = Math.min(ends[ends.length - 1].y, bottomLimit);
  for (let i = ends.length - 2; i >= 0; i--) ends[i].y = Math.min(ends[i].y, ends[i + 1].y - gap);
  for (const end of ends) {
    const text = svg("text", { x: left + plotW + 10, y: end.y, class: "end-label" });
    text.textContent = `${end.s.name} ${end.value}`;
    root.append(text);
  }

  const cross = svg("line", { y1: top, y2: top + plotH, stroke: "var(--axis)", "stroke-width": 1, visibility: "hidden" });
  root.append(cross);
  const hit = svg("rect", { x: left, y: top, width: plotW, height: plotH, fill: "transparent" });
  root.append(hit);
  const tip = el("div", { class: "tooltip", style: "display:none" });

  function show(clientX) {
    const box = root.getBoundingClientRect();
    const px = ((clientX - box.left) / box.width) * W;
    const i = dates.length === 1 ? 0 : Math.max(0, Math.min(dates.length - 1, Math.round(((px - left) / plotW) * (dates.length - 1))));
    cross.setAttribute("x1", x(i));
    cross.setAttribute("x2", x(i));
    cross.setAttribute("visibility", "visible");
    const rows = [...series].sort((a, b) => b.values[i] - a.values[i]).map((s) =>
      el("div", { class: "row" }, [el("span", { class: "key" }, [el("i", { style: `--c:${s.color}` }), s.name]), el("strong", { text: s.values[i] })])
    );
    tip.replaceChildren(el("div", { class: "when", text: dates[i] }), ...rows);
    tip.style.display = "block";
    const leftPx = (x(i) / W) * box.width;
    tip.style.left = `${Math.min(leftPx + 12, box.width - tip.offsetWidth)}px`;
    tip.style.top = "24px";
  }
  const hide = () => { tip.style.display = "none"; cross.setAttribute("visibility", "hidden"); };
  hit.addEventListener("pointermove", (e) => show(e.clientX));
  hit.addEventListener("pointerdown", (e) => show(e.clientX));
  hit.addEventListener("pointerleave", (e) => { if (e.pointerType === "mouse") hide(); });
  onOutsideTap(container, hide);

  const legend = el("div", { class: "legend-line" }, series.map((s) => el("span", { class: "key" }, [el("i", { style: `--c:${s.color}` }), s.name])));
  container.append(legend, root, tip);
}

// 長條圖：單一數列，每週一根，hover 顯示數值。
function barChart(container, title, labels, values, format) {
  container.replaceChildren(el("h3", { text: title }));
  if (!labels.length) {
    container.append(el("p", { class: "empty", text: "第一個週次結算後才會有資料（每週一 00:07）。" }));
    return;
  }
  const W = Math.max(320, container.clientWidth || 480), H = 200, left = 36, right = 12, top = 16, bottom = 28;
  const plotW = W - left - right, plotH = H - top - bottom;
  const maxValue = Math.max(1, ...values.map((v) => v ?? 0));
  const band = plotW / labels.length;
  const barW = Math.min(24, band - 4);
  const root = svg("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": title });
  root.append(svg("line", { x1: left, x2: left + plotW, y1: top + plotH, y2: top + plotH, stroke: "var(--axis)", "stroke-width": 1 }));
  const tip = el("div", { class: "tooltip", style: "display:none" });
  labels.forEach((label, i) => {
    const v = values[i];
    const cx = left + band * i + band / 2;
    if (v !== null && v !== undefined) {
      const h = Math.max(1, (v / maxValue) * plotH);
      // 4px 圓角在資料端，底部是直角。
      const x0 = cx - barW / 2, y0 = top + plotH - h, r = Math.min(4, h);
      root.append(svg("path", {
        d: `M${x0},${top + plotH} V${y0 + r} Q${x0},${y0} ${x0 + r},${y0} H${x0 + barW - r} Q${x0 + barW},${y0} ${x0 + barW},${y0 + r} V${top + plotH} Z`,
        fill: "var(--series-1)",
      }));
    }
    const hit = svg("rect", { x: left + band * i, y: top, width: band, height: plotH, fill: "transparent" });
    const showBar = () => {
      tip.replaceChildren(el("div", { class: "when", text: label }), el("strong", { text: v === null || v === undefined ? "未填" : format(v) }));
      tip.style.display = "block";
      const box = root.getBoundingClientRect();
      tip.style.left = `${Math.min((cx / W) * box.width + 12, box.width - tip.offsetWidth)}px`;
      tip.style.top = "24px";
    };
    hit.addEventListener("pointermove", showBar);
    hit.addEventListener("pointerdown", showBar);
    hit.addEventListener("pointerleave", (e) => { if (e.pointerType === "mouse") tip.style.display = "none"; });
    root.append(hit);
    if (labels.length <= 13 || i % 2 === 0) {
      const text = svg("text", { x: cx, y: H - 8, "text-anchor": "middle" });
      text.textContent = label.replace(/^\d{4}-/, "");
      root.append(text);
    }
  });
  onOutsideTap(container, () => { tip.style.display = "none"; });
  container.append(root, tip);
}

// 觸控裝置沒有「移出」，點到圖以外的地方才收起 tooltip。
const outsideHandlers = new Map();
function onOutsideTap(container, hide) {
  outsideHandlers.set(container, hide);
}
document.addEventListener("pointerdown", (e) => {
  for (const [container, hide] of outsideHandlers) {
    if (!container.contains(e.target)) hide();
  }
});


// ---- 每週 ----

function renderWeek(summary, weeks) {
  const w = summary.week;
  document.getElementById("week-title").textContent = `${w.label || w.id} · ${w.start.slice(5)} – ${w.end.slice(5)}${w.reduced ? " · 降載" : ""}`;
  const items = [
    ...w.auto.map((i) => el("li", {}, [
      el("span", { class: `mark ${i.ok ? "ok" : ""}`, text: i.ok ? "✓" : "○", "aria-label": i.ok ? "完成" : "未完成" }),
      el("span", {}, [i.text, el("span", { class: "detail", text: ` ${i.note}` })]),
    ])),
    ...w.manual.map(manualItem),
  ];
  document.getElementById("week").replaceChildren(...(items.length ? items : [el("li", { class: "empty", text: "這週沒有排目標" })]));
  document.getElementById("week-link").replaceChildren(...(w.issue_url ? [link("到週 Issue 勾選 ☐ 項目與填時數 →", w.issue_url)] : []));

  const rows = [...weeks].reverse().map((x) => [x.label || x.id, `${x.done}/${x.total}`, x.hours ?? "–"]);
  document.getElementById("weeks-table").replaceChildren(
    rows.length ? table([{ label: "週" }, { label: "完成", num: true }, { label: "時數", num: true }], rows) : el("p", { class: "empty", text: "週一結算後出現" }),
  );
}

// 圖表要量容器寬度，所以只在分頁顯示時畫。
function drawCharts(tab, summary, history, weeks) {
  const dates = history.map((row) => row.date);
  if (tab === "pr") lineChart(document.getElementById("chart-merged"), "Merged 累計", historySeries(summary, history, "merged"), dates);
  if (tab === "review") lineChart(document.getElementById("chart-reviews"), "Review 累計", historySeries(summary, history, "reviews"), dates);
  if (tab === "week") {
    const labels = weeks.map((x) => x.label || x.id);
    barChart(document.getElementById("chart-completion"), "完成率", labels, weeks.map((x) => (x.completion === null ? null : Math.round(x.completion * 100))), (v) => `${v}%`);
    barChart(document.getElementById("chart-hours"), "投入時數", labels, weeks.map((x) => x.hours), (v) => `${v} 小時`);
  }
}

async function main() {
  const [summary, history, weeks] = await Promise.all([
    loadJSON("data/summary.json", null),
    loadJSON("data/history.json", []),
    loadJSON("data/weeks.json", []),
  ]);
  if (!summary) {
    document.getElementById("meta").textContent = "讀不到資料，請先執行 tracker workflow。";
    return;
  }
  renderHeader(summary);
  renderOverview(summary);
  renderGoals(summary);
  renderPR(summary);
  renderReview(summary);
  renderWeek(summary, weeks);

  const tabs = ["overview", "goals", "pr", "review", "week"];
  const current = () => (tabs.includes(location.hash.slice(1)) ? location.hash.slice(1) : "overview");
  function show() {
    const tab = current();
    for (const name of tabs) document.getElementById(`tab-${name}`).hidden = name !== tab;
    for (const button of document.querySelectorAll("#tabs button")) {
      button.setAttribute("aria-current", button.dataset.tab === tab ? "page" : "false");
    }
    drawCharts(tab, summary, history, weeks);
  }
  for (const button of document.querySelectorAll("#tabs button")) {
    button.addEventListener("click", () => { location.hash = button.dataset.tab; window.scrollTo(0, 0); });
  }
  window.addEventListener("hashchange", show);
  let lastWidth = window.innerWidth, timer;
  window.addEventListener("resize", () => {
    if (window.innerWidth === lastWidth) return;
    lastWidth = window.innerWidth;
    clearTimeout(timer);
    timer = setTimeout(show, 150);
  });
  show();
}

main();
