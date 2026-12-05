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
  on_track: { text: "進度正常", tone: "good" },
  done: { text: "完成", tone: "good" },
  behind: { text: "稍落後", tone: "warning" },
  off_track: { text: "落後", tone: "critical" },
  open: { text: "未完成", tone: "" },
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
  return el("label", {}, [labelText, control]);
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

// ---- 各區塊 ----

function renderHeader(summary) {
  const { start, end } = summary.period;
  document.getElementById("title").textContent = `OSS roadmap ${start.slice(0, 7)} 至 ${end.slice(0, 7)}`;
  document.getElementById("trend-note").textContent =
    `每天一個點。review 從 ${start} 起算，只計入有具體意見的 review；merged 含計畫開始前的數量。`;
  const meta = document.getElementById("meta");
  const parts = [
    `資料時間 ${formatTaipei(summary.generated_at)}（台北），每天 06:17 更新`,
    link("plan.yaml", "https://github.com/vito-lin-dev/oss-tracker/blob/main/plan.yaml"),
  ];
  if (summary.week.issue_url) parts.push(link("本週 Issue", summary.week.issue_url));
  meta.replaceChildren(...parts);

  const banners = document.getElementById("banners");
  const ageHours = (Date.now() - new Date(summary.generated_at)) / 36e5;
  if (ageHours > STALE_HOURS) {
    banners.append(el("div", { class: "banner", text: `資料已超過 ${Math.round(ageHours)} 小時沒有更新，請檢查 Actions 的 tracker workflow 是否失敗或被停用。` }));
  }
  if (summary.token_expiration) {
    const daysLeft = Math.floor((new Date(summary.token_expiration.slice(0, 10)) - Date.now()) / 864e5);
    if (daysLeft <= 30) {
      banners.append(el("div", { class: "banner", text: `TRACKER_TOKEN 將在 ${daysLeft} 天後到期，到期後每日更新會失敗，請換新 token。` }));
    }
  }
}

function renderGoals(summary) {
  const tiles = Object.entries(summary.projects)
    .filter(([, p]) => p.role !== "auxiliary")
    .map(([, p]) => {
      let state;
      if (p.owner === true) state = el("span", { class: "status good", text: `已列入 ${Object.keys(p.owner_hits).join("、")}` });
      else if (p.owner === false) state = el("span", { class: "status", text: "尚未列入" });
      else if (p.role === "depth") state = el("span", { class: "status", text: `merged ${p.merged} · review ${p.reviews}` });
      else state = el("span", { class: "status", text: "無法判定（owner 檔讀不到）" });
      const role = p.role === "maintainer" ? "maintainer 目標" : "深度目標";
      return el("div", { class: "tile" }, [
        el("div", { class: "name" }, [link(p.name, `https://github.com/${p.repo}`)]),
        el("div", { class: "goal", text: `${role}：${p.goal}` }),
        state,
      ]);
    });
  document.getElementById("goals").replaceChildren(...tiles);
}

// 目標分三組：PR、Review、其他。每一列都用同一種寫法：現在 / 目標、達成率、一句白話說明。
const PR_METRICS = ["merged", "merged_in_target", "features", "prs_resolved"];
const UNIT = { merged: "個", merged_in_target: "個", features: "個", reviews: "則" };

function targetRatio(t) {
  if ("target" in t) return Math.min(1, t.value / t.target);
  return t.value === true ? 1 : 0;
}

function targetRow(t, required) {
  const tone = (STATUS[t.status] || {}).tone || "";
  const percent = Math.round(targetRatio(t) * 100);
  const head = el("div", { class: "label" }, [t.label, required ? el("span", { class: "badge", text: "必達" }) : null]);
  const children = [head];
  if ("target" in t) {
    const unit = UNIT[t.metric] || "";
    const should = Math.min(t.target, Math.floor(t.expected));
    children.push(el("div", { class: "value" }, [el("strong", { text: `${t.value} / ${t.target}` }), ` ${unit}　${percent}%`]), statusBadge(t.status));
    children.push(el("div", { class: "meter", role: "img", "aria-label": `${t.value} / ${t.target}` }, [
      el("div", { class: "fill", style: `width:${percent}%; background: var(--${tone || "neutral"})` }),
      el("div", { class: "expected", style: `left: calc(${Math.min(100, (t.expected / t.target) * 100)}% - 1px)` }),
    ]));
    let words;
    if (t.value >= t.target) words = "已達成本季目標。";
    else if (t.value >= should) words = `照時間進度現在應該有 ${should} ${unit}，目前沒有落後。季末前還要 ${t.target - t.value} ${unit}。`;
    else words = `照時間進度現在應該有 ${should} ${unit}，還差 ${should - t.value} ${unit}。季末前總共還要 ${t.target - t.value} ${unit}。`;
    children.push(el("div", { class: "detail", text: words }));
  } else {
    const text = t.value === true ? "已完成" : t.value === false ? "還沒完成" : "無法判定";
    children.push(el("div", { class: "value" }, [el("strong", { text })]), statusBadge(t.status));
    if (t.value === false && t.detail.length) {
      children.push(el("div", { class: "detail", text: `還沒有結論的 PR：${t.detail.map((n) => `#${n}`).join("、")}` }));
    }
  }
  if (required && t.on_fail && t.status !== "done") {
    children.push(el("div", { class: "detail", text: `季末沒達成的話：${t.on_fail}` }));
  }
  return el("div", { class: "target" }, children);
}

function renderQuarter(summary) {
  const q = summary.quarter;
  if (!q) {
    document.getElementById("quarter-title").textContent = "本季";
    document.getElementById("hero").replaceChildren(el("p", { class: "empty", text: "今天不在任何季度內，請在 plan.yaml 加上季度。" }));
    return;
  }
  const all = [...q.gates.map((t) => ({ t, required: true })), ...q.milestones.map((t) => ({ t, required: false }))];
  document.getElementById("quarter-title").textContent = `本季達成率 · ${q.id} 第 ${q.week_number} 週`;
  document.getElementById("quarter-note").textContent = `${q.start} 至 ${q.end}`;

  // 總達成率 = 每個目標的完成比例取平均；和「時間過了多少」放在一起比。
  const done = Math.round((all.reduce((sum, x) => sum + targetRatio(x.t), 0) / Math.max(1, all.length)) * 100);
  const time = Math.round(q.fraction * 100);
  const bar = (label, percent, color) => el("div", { class: "hero-row" }, [
    el("div", { class: "hero-label", text: label }),
    el("div", { class: "hero-number", text: `${percent}%` }),
    el("div", { class: "meter" }, [el("div", { class: "fill", style: `width:${percent}%; background:${color}` })]),
  ]);
  document.getElementById("hero").replaceChildren(
    bar("目標完成", done, "var(--series-1)"),
    bar("時間已過", time, "var(--neutral)"),
  );
  const count = (statuses) => all.filter((x) => statuses.includes(x.t.status)).length;
  const verdict = done >= time ? "完成比例跟得上時間。" : `完成比例比時間少 ${time - done} 個百分點。`;
  let note = `${verdict}共 ${all.length} 項目標：已完成 ${count(["done"])} 項、進度正常 ${count(["on_track"])} 項、落後 ${count(["behind", "off_track"])} 項、還沒完成 ${count(["open", "unknown"])} 項。進度條上的黑線是照時間比例現在應該到的位置。`;
  if (q.is_last_day) note += q.gates_passed ? " 季末判定：必達項目全部通過。" : " 季末判定：必達項目沒有全部通過。";
  document.getElementById("hero-note").textContent = note;

  const rows = (filter) => all.filter((x) => filter(x.t)).map((x) => targetRow(x.t, x.required));
  const fill = (id, items) => document.getElementById(id).replaceChildren(...(items.length ? items : [el("p", { class: "empty", text: "本季沒有這一類的目標。" })]));
  fill("targets-pr", rows((t) => PR_METRICS.includes(t.metric)));
  fill("targets-review", rows((t) => t.metric === "reviews"));
  const other = rows((t) => !PR_METRICS.includes(t.metric) && t.metric !== "reviews");
  document.getElementById("other-section").hidden = other.length === 0;
  fill("targets-other", other);

  document.getElementById("review-note").textContent =
    `我對別人 PR 做的 review，從 ${summary.period.start} 起算。有留下具體意見才算；只按 approve 的要在週 Issue 確認讀過 diff。`;
  const projects = Object.values(summary.projects);
  const monthly = (now, target) => (target === undefined ? `${now}` : `${now} / ${target}`);
  document.getElementById("pr-numbers").replaceChildren(table(
    [{ label: "專案" }, { label: "已 merge", num: true }, { label: "審查中", num: true }, { label: "本月 merge / 目標", num: true }],
    projects.map((p) => [p.name, p.merged, p.open, monthly(p.month.merged, p.month.targets.merged)]),
  ));
  document.getElementById("review-numbers").replaceChildren(table(
    [{ label: "專案" }, { label: "累計", num: true }, { label: "待確認", num: true }, { label: "本月 / 目標", num: true }],
    projects.map((p) => [p.name, p.reviews, p.pending_reviews.length, monthly(p.month.reviews, p.month.targets.reviews)]),
  ));
}

function renderWeek(summary) {
  const w = summary.week;
  document.getElementById("week-title").textContent = `本週 ${w.id}${w.label ? `（${w.label}）` : ""}`;
  const note = [`${w.start} 至 ${w.end}`];
  if (w.reduced) note.push("降載週");
  if (!w.planned) note.push("這一週還沒有在 plan.yaml 排目標");
  document.getElementById("week-note").textContent = note.join(" · ");
  const items = [
    ...w.auto.map((i) =>
      el("li", {}, [
        el("span", { class: `mark ${i.ok ? "ok" : ""}`, text: i.ok ? "✓" : "–", "aria-label": i.ok ? "完成" : "未完成" }),
        el("span", {}, [i.text, el("span", { class: "detail", text: `　${i.note}` })]),
      ])
    ),
    ...w.manual.map((text) =>
      el("li", {}, [el("span", { class: "mark", text: "□", "aria-label": "人工項目" }), el("span", {}, [text, el("span", { class: "detail", text: "　在週 Issue 勾選" })])])
    ),
  ];
  document.getElementById("week").replaceChildren(...(items.length ? items : [el("li", { class: "empty", text: "本週沒有排目標。" })]));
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

function renderTrends(summary, history) {
  const keys = Object.keys(PROJECT_COLOR).filter((k) => summary.projects[k]);
  const dates = history.map((row) => row.date);
  const build = (metric) => keys.map((k) => ({
    name: summary.projects[k].name,
    color: PROJECT_COLOR[k],
    values: history.map((row) => (row[k] ? row[k][metric] : 0)),
  }));
  lineChart(document.getElementById("chart-reviews"), "Review 累計", build("reviews"), dates);
  lineChart(document.getElementById("chart-merged"), "Merged 累計", build("merged"), dates);

  const headers = [{ label: "日期" }, ...keys.flatMap((k) => [
    { label: `${summary.projects[k].name} merged`, num: true },
    { label: `${summary.projects[k].name} review`, num: true },
  ])];
  const rows = [...history].reverse().map((row) => [row.date, ...keys.flatMap((k) => [row[k]?.merged ?? "", row[k]?.reviews ?? ""])]);
  document.getElementById("history-table").replaceChildren(table(headers, rows));
}

function renderWeeks(weeks) {
  const labels = weeks.map((w) => w.id);
  barChart(document.getElementById("chart-completion"), "每週完成率", labels, weeks.map((w) => (w.completion === null ? null : Math.round(w.completion * 100))), (v) => `${v}%`);
  barChart(document.getElementById("chart-hours"), "每週投入時數", labels, weeks.map((w) => w.hours), (v) => `${v} 小時`);
  const rows = [...weeks].reverse().map((w) => [
    `${w.id}${w.label ? `（${w.label}）` : ""}`,
    `${w.done}/${w.total}`,
    w.hours ?? "未填",
    w.unfinished_manual.concat(w.auto.filter((i) => !i.ok).map((i) => i.text)).join("、") || "—",
  ]);
  document.getElementById("weeks-table").replaceChildren(
    table([{ label: "週" }, { label: "完成", num: true }, { label: "時數", num: true }, { label: "未完成" }], rows)
  );
}

function renderTodo(summary) {
  const items = [];
  for (const p of Object.values(summary.projects)) {
    const short = p.repo.split("/")[1];
    for (const w of p.waiting) {
      const what = w.kind === "review_request" ? "請你 review" : `${w.who} 留言等你回覆`;
      items.push(el("li", {}, [link(`${short}#${w.number}`, w.url), ` ${w.title}：${what}（${w.since.slice(0, 10)}）`]));
    }
    for (const issue of p.stale_claims) {
      items.push(el("li", {}, [link(`${short}#${issue.number}`, issue.url), ` 認領 ${issue.days} 天，還沒有 PR`]));
    }
    for (const r of p.pending_reviews) {
      items.push(el("li", {}, [link(`${short}#${r.number}`, r.url), " 只有空白 approve，讀過 diff 的話在週 Issue 勾選"]));
    }
    for (const pr of p.unclassified || []) {
      items.push(el("li", {}, [link(`${short}#${pr.number}`, pr.url), " 已 merge，確認是否算 important feature 後更新 plan.yaml"]));
    }
  }
  document.getElementById("todo").replaceChildren(...(items.length ? items : [el("li", { class: "empty", text: "目前沒有。" })]));
}

function renderDirs(summary) {
  const router = summary.projects["llm-d-router"];
  if (!router || !router.target_dirs) return;
  const rows = Object.entries(router.target_dirs).map(([key, info]) => {
    const inScope = router.prs.filter((pr) => pr.dirs.includes(key));
    const open = inScope.filter((pr) => pr.state === "OPEN" || pr.state === "DRAFT");
    return [
      `${key}：${info.label}`,
      info.code.length,
      open.length,
      info.code.map((n) => `#${n}`).join("、") || "—",
      info.docs.map((n) => `#${n}`).join("、") || "—",
    ];
  });
  document.getElementById("dirs").replaceChildren(table(
    [{ label: "候選" }, { label: "merged", num: true }, { label: "進行中", num: true }, { label: "merged PR" }, { label: "只改文件" }],
    rows,
  ));
}

function renderPRs(summary) {
  const all = Object.entries(summary.projects).flatMap(([key, p]) => p.prs.map((pr) => ({ ...pr, key, project: p.name, repo: p.repo })));
  const filter = { project: "", state: "", dir: "" };
  const stateText = { OPEN: "審查中", DRAFT: "draft", MERGED: "merged", CLOSED: "關閉" };

  function draw() {
    const rows = all
      .filter((pr) => !filter.project || pr.key === filter.project)
      .filter((pr) => !filter.state || pr.state === filter.state)
      .filter((pr) => !filter.dir || pr.dirs.includes(filter.dir) || pr.docs_dirs.includes(filter.dir))
      .map((pr) => [
        pr.project,
        link(`#${pr.number}`, pr.url),
        pr.title,
        stateText[pr.state] || pr.state,
        pr.created,
        pr.merged || "",
        pr.dirs.concat(pr.docs_dirs.map((d) => `${d}（文件）`)).join("、"),
      ]);
    document.getElementById("prs").replaceChildren(
      table([{ label: "專案" }, { label: "PR" }, { label: "標題" }, { label: "狀態" }, { label: "建立" }, { label: "merge" }, { label: "候選" }], rows),
      el("div", { class: "count", text: `${rows.length} 筆` }),
    );
  }
  const projectOptions = [["", "全部"], ...Object.entries(summary.projects).map(([k, p]) => [k, p.name])];
  document.getElementById("pr-filters").replaceChildren(
    select("專案", projectOptions, (v) => { filter.project = v; draw(); }),
    select("狀態", [["", "全部"], ["OPEN", "審查中"], ["DRAFT", "draft"], ["MERGED", "merged"], ["CLOSED", "關閉"]], (v) => { filter.state = v; draw(); }),
    select("llm-d-router 候選", [["", "全部"], ["A", "A"], ["B", "B"], ["C", "C"]], (v) => { filter.dir = v; draw(); }),
  );
  draw();
}

function renderReviews(summary) {
  const all = Object.entries(summary.projects).flatMap(([key, p]) => p.review_list.map((r) => ({ ...r, key, project: p.name })));
  const filter = { project: "", kind: "" };
  function draw() {
    const rows = all
      .filter((r) => !filter.project || r.key === filter.project)
      .filter((r) => !filter.kind || (filter.kind === "pending") === r.pending)
      .sort((a, b) => b.date.localeCompare(a.date))
      .map((r) => [r.project, link(`#${r.number}`, r.url), r.title, r.author || "", r.date, r.pending ? "待確認" : "計入"]);
    document.getElementById("reviews").replaceChildren(
      table([{ label: "專案" }, { label: "PR" }, { label: "標題" }, { label: "作者" }, { label: "日期" }, { label: "狀態" }], rows),
      el("div", { class: "count", text: `${rows.length} 筆` }),
    );
  }
  const projectOptions = [["", "全部"], ...Object.entries(summary.projects).map(([k, p]) => [k, p.name])];
  document.getElementById("review-filters").replaceChildren(
    select("專案", projectOptions, (v) => { filter.project = v; draw(); }),
    select("狀態", [["", "全部"], ["counted", "計入"], ["pending", "待確認"]], (v) => { filter.kind = v; draw(); }),
  );
  draw();
}

async function main() {
  const [summary, history, weeks] = await Promise.all([
    loadJSON("data/summary.json", null),
    loadJSON("data/history.json", []),
    loadJSON("data/weeks.json", []),
  ]);
  if (!summary) {
    document.getElementById("meta").textContent = "讀不到 data/summary.json，請先執行一次 tracker workflow。";
    return;
  }
  renderHeader(summary);
  renderGoals(summary);
  renderQuarter(summary);
  renderWeek(summary);
  renderTrends(summary, history);
  renderWeeks(weeks);
  let lastWidth = window.innerWidth;
  let timer;
  window.addEventListener("resize", () => {
    if (window.innerWidth === lastWidth) return; // 手機捲動時網址列伸縮只改高度
    lastWidth = window.innerWidth;
    clearTimeout(timer);
    timer = setTimeout(() => { renderTrends(summary, history); renderWeeks(weeks); }, 150);
  });
  renderTodo(summary);
  renderDirs(summary);
  renderPRs(summary);
  renderReviews(summary);
}

main();
