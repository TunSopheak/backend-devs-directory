const PAGE = 50;
const UNKNOWN = "Unknown";
const $ = (id) => document.getElementById(id);

let people = [];
let shown = PAGE;

// names come from GitHub profiles, so always use textContent and never innerHTML
function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

// fill a select with the values we really have, most common first
function fillSelect(id, values) {
  const counts = new Map();
  for (const v of values) counts.set(v, (counts.get(v) || 0) + 1);
  const sorted = [...counts].sort((a, b) => (a[0] === UNKNOWN) - (b[0] === UNKNOWN) || b[1] - a[1]);

  const select = $(id);
  const current = select.value;
  select.length = 1; // keep "All"
  for (const [value] of sorted) select.add(new Option(value, value));
  select.value = counts.has(current) ? current : "";
}

function fillCities() {
  const country = $("country").value;
  fillSelect("city", people.filter((p) => !country || p.country === country).map((p) => p.city));
}

function isRecent(p) {
  return p.score_parts.recent_day_count > 0;
}

function filtered() {
  const text = $("search").value.trim().toLowerCase();
  const country = $("country").value;
  const city = $("city").value;
  const language = $("language").value;
  const framework = $("framework").value;
  const sort = $("sort").value;
  const recent = $("recent").checked;

  return people
    .filter((p) =>
      $(p.backend).checked &&
      (!recent || isRecent(p)) &&
      (!country || p.country === country) &&
      (!city || p.city === city) &&
      (!language || p.backend_languages.includes(language)) &&
      (!framework || p.frameworks.includes(framework)) &&
      (!text || p.login.toLowerCase().includes(text) || (p.name || "").toLowerCase().includes(text)))
    .sort((a, b) => b[sort] - a[sort]);
}

function breakdown(p) {
  const s = p.score_parts;
  const rows = [
    ["Contributions", s.contributions],
    [`Active days (${s.active_day_count} of 365)`, s.active_days],
    [`Merged pull requests (${s.merged_pr_count})`, s.merged_prs],
    [`Stars on own repos (${s.star_count})`, s.stars],
    [`Active days, last 90 (${s.recent_day_count})`, s.recent],
  ].map(([label, points]) => [label, points.toFixed(1)]);
  if (s.burst_penalty < 1) rows.push(["Many contributions on few days", "× " + s.burst_penalty]);
  rows.push(["Score", p.score.toFixed(1)]);

  const table = el("table", "parts");
  for (const [label, value] of rows) {
    const row = table.insertRow();
    const head = el("th", "", label);
    head.scope = "row";
    row.append(head, el("td", "", value));
  }
  return table;
}

function personRow(p, rank) {
  const li = el("li");

  const who = el("div");
  who.append(el("div", "name", p.name || p.login));
  const sub = el("div", "sub");
  const link = el("a", "", p.login);
  link.href = "https://github.com/" + encodeURIComponent(p.login);
  sub.append(link, " · " + (p.city === UNKNOWN ? p.country : p.city));
  who.append(sub);
  if (isRecent(p)) who.append(el("div", "recent", "active recently"));

  const tags = el("div", "tags");
  for (const x of p.backend_languages) tags.append(el("span", "", x));
  for (const x of p.frameworks) tags.append(el("span", "framework", x));

  const number = el("div", "number", p.contributions.toLocaleString("en"));
  number.append(el("small", "", "contributions"));

  const score = el("button", "score", p.score.toFixed(1));
  score.type = "button";
  score.setAttribute("aria-expanded", "false");
  score.setAttribute("aria-label", `Score ${p.score.toFixed(1)}, show breakdown for ${p.login}`);
  score.addEventListener("click", () => {
    const open = li.querySelector(".parts");
    if (open) open.remove();
    else li.append(breakdown(p));
    score.setAttribute("aria-expanded", String(!open));
  });

  li.append(el("span", "rank", rank), who, tags, number, score);
  return li;
}

function render() {
  const result = filtered();
  $("list").replaceChildren(...result.slice(0, shown).map((p, i) => personRow(p, i + 1)));
  $("more").hidden = result.length <= shown;
  $("count").textContent = result.length
    ? `${result.length.toLocaleString("en")} ${result.length === 1 ? "developer" : "developers"}`
    : "Nobody matches these filters.";
}

function update() {
  shown = PAGE;
  render();
}

async function start() {
  try {
    const res = await fetch("data/public.json");
    if (!res.ok) throw new Error(res.status);
    people = await res.json();
  } catch {
    $("count").textContent = "Could not load the list. Please reload the page.";
    return;
  }
  for (const p of people) {
    p.country = p.country || UNKNOWN;
    p.city = p.city || UNKNOWN;
  }

  fillSelect("country", people.map((p) => p.country));
  fillSelect("language", people.flatMap((p) => p.backend_languages));
  fillSelect("framework", people.flatMap((p) => p.frameworks));
  fillCities();

  $("country").addEventListener("input", fillCities); // runs before update below
  $("filters").addEventListener("input", update);
  $("filters").addEventListener("submit", (e) => e.preventDefault());
  $("more").addEventListener("click", () => {
    shown += PAGE;
    render();
  });
  render();
}

start();
