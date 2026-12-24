import { t, isChinese, switchLanguage } from "./text.js";
import { treemap } from "./treemap.js";

const $ = (id) => document.getElementById(id);
addEventListener("hashchange", () => location.reload()); // the address of a new start, opened in the old tab
if (location.hash.length > 1) { sessionStorage.token = location.hash.slice(1); history.replaceState(null, "", "/"); }

// Builds an element. Text always goes in as text, never as HTML.
function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (key in node && key !== "style") node[key] = value;
    else if (value !== null && value !== false) node.setAttribute(key, value);
  }
  node.append(...children.flat().filter((c) => c !== null && c !== undefined && c !== false));
  return node;
}

async function ask(name, values = {}, method = "GET") {
  const get = method === "GET";
  const response = await fetch(`/api/${name}${get ? "?" + new URLSearchParams(values) : ""}`, {
    method, headers: { "X-Token": sessionStorage.token || "" }, body: get ? undefined : JSON.stringify(values),
  }).catch(() => { throw new Error(t("stopped")); });
  const answer = await response.json();
  if (!response.ok) throw new Error(answer.error);
  return answer;
}
const send = (name, values) => ask(name, values, "POST");

const view = { page: "", path: "", projects: null, details: null, outdated: null, holes: null, checking: false, only: "all", folders: [] };
let visit = 0; // grows with every change of page, so that late answers for an old page are dropped

const normal = (name) => name.replace(/[-_.]+/g, "-").toLowerCase();
function bytes(n) {
  const units = ["B", "KB", "MB", "GB"];
  let i = 0;
  while (n >= 1000 && i < 3) { n /= 1000; i++; }
  return `${n.toFixed(i && n < 10 ? 1 : 0)} ${units[i]}`;
}
const spinner = () => el("span", { className: "spin", role: "status", ariaLabel: t("working") });
const failure = (error) => el("div", { className: "card" }, el("div", { className: "body bad" }, el("pre", { style: "white-space:pre-wrap;margin:0" }, error.message)));

// Commands and their output

let watched = 0;
async function run(action, values = {}) {
  $("dialog").close();
  try { return await follow(await send("run", { action, ...values })); } catch (error) { refused(action, error); }
}
// A command that could not start must not cover the one that is running.
function refused(command, error) {
  if (document.body.classList.contains("busy") && error.message !== t("stopped")) dialog(el("p", { className: "bad" }, error.message), el("div", { className: "row" }, el("button", { onclick: () => $("dialog").close() }, t("close"))));
  else showOutput({ command, output: error.message, code: 1 });
}
// `uv sync` takes away what a project does not ask for. Say so first.
async function careful(path, action) {
  let loose = [];
  try { ({ loose } = await ask("project", { path })); } catch { /* the command itself will show what is wrong */ }
  if (loose.length) confirmThen(t("alsoRemoves"), `${t("alsoRemovesText")} ${loose.join(", ")}`, t("goOn"), action); else action();
}
function showOutput(job) {
  const running = job.code === null;
  if (!running) $("console").hidden = false; // while it runs, it stays closed when the user closed it
  $("console-state").replaceChildren(running ? spinner() : job.code ? `✕ ${t("failed")}` : `✓ ${t("done")}`);
  $("console-command").textContent = `$ ${job.command}`;
  $("console-undo").hidden = running || !job.undo; $("console-undo").textContent = t("undo");
  $("console-stop").hidden = !running; $("console-stop").textContent = t("stop");
  if ($("console-output").textContent !== job.output) { $("console-output").textContent = job.output; $("console-output").scrollTop = 1e9; }
  document.body.classList.toggle("busy", running);
}
async function follow(job) {
  watched = job.id;
  $("console").hidden = false;
  $("console-undo").onclick = () => careful(job.project, async () => { try { await follow(await send("undo", { id: job.id })); } catch (error) { refused(job.command, error); } });
  $("console-stop").onclick = () => send("stop", { id: job.id }).catch((error) => refused(job.command, error));
  while (true) {
    if (watched === job.id) showOutput(job);
    if (job.code !== null) break;
    await new Promise((resolve) => setTimeout(resolve, 250));
    job = await ask("job", { id: job.id });
  }
  await reload();
  return job;
}

// Dialogs

function dialog(...content) { $("dialog").replaceChildren(...content); if (!$("dialog").open) $("dialog").showModal(); }
function confirmThen(title, text, label, action) {
  dialog(el("h2", {}, title), el("p", { className: "soft" }, text), el("div", { className: "row" },
    el("button", { onclick: () => $("dialog").close() }, t("cancel")), el("button", { className: "danger", onclick: () => { $("dialog").close(); action(); } }, label)));
}

function foldersDialog(message = "") {
  const input = el("input", { placeholder: t("folderHint"), style: "flex:1" });
  const change = async (name, folder) => {
    try { view.folders = await send(name, { folder }); foldersDialog(); await reload(); } catch (error) { foldersDialog(error.message); }
  };
  dialog(el("h2", {}, t("folders")), el("p", { className: "soft" }, t("folderText")),
    el("ul", {}, view.folders.map((f) => el("li", {}, el("code", { style: "flex:1" }, f), el("button", { onclick: () => change("remove-folder", f) }, t("remove"))))),
    el("form", { className: "add", onsubmit: (e) => { e.preventDefault(); change("add-folder", input.value.trim()); } }, input, el("button", { className: "main" }, t("addFolder"))),
    message && el("p", { className: "bad" }, message), el("div", { className: "row" }, el("button", { onclick: () => $("dialog").close() }, t("close"))));
  input.focus();
}

// The shortest way from something the user added to this package.
function reason(name) {
  const own = new Set(view.details.dependencies.map((d) => normal(d.name)));
  const parents = new Map();
  for (const p of view.details.packages) for (const need of p.needs) (parents.get(normal(need)) ?? parents.set(normal(need), []).get(normal(need))).push(normal(p.name));
  const queue = [[normal(name)]], seen = new Set();
  while (queue.length) {
    const way = queue.shift();
    if (own.has(way[0])) return way;
    for (const parent of parents.get(way[0]) || []) if (!seen.has(parent)) { seen.add(parent); queue.push([parent, ...way]); }
  }
  return null;
}

async function packageDialog(p) {
  const own = view.details.dependencies.filter((d) => normal(d.name) === normal(p.name)), way = reason(p.name);
  const more = el("div", {}, spinner());
  dialog(el("h2", {}, p.name, " ", el("span", { className: "soft" }, p.version)), more,
    el("p", { style: "margin-top:12px" }, el("b", {}, t("why"))), el("p", {}, own.length ? t("own") : way ? way.join(" → ") : "–"),
    p.needs.length ? [el("p", { style: "margin-top:12px" }, el("b", {}, t("needs"))), el("p", {}, p.needs.join(", "))] : null,
    el("div", { className: "row" }, el("button", { onclick: () => $("dialog").close() }, t("close"))));
  let info;
  try { info = await ask("pypi", { name: p.name }); } catch (error) { more.replaceChildren(el("p", { className: "bad" }, error.message)); return; }
  if (!info) { more.replaceChildren(el("p", { className: "soft" }, t("notFound"))); return; }
  const choice = el("select", {}, info.versions.map((v) => el("option", { value: v.version, selected: v.version === p.version }, `${v.version}  (${v.date})`)));
  more.replaceChildren(el("p", {}, info.summary), el("p", { className: "soft" }, [`${t("latest")} ${info.version}`, info.license, info.requires && `Python ${info.requires}`].filter(Boolean).join(" · ")),
    ...(own.length && !own[0].marker && view.details.managed ? [el("div", { className: "add", style: "margin-top:12px" }, el("span", { style: "align-self:center" }, t("versions")), choice,
      el("button", { onclick: () => run("add", { path: view.path, where: own[0].where, packages: [`${own[0].name}${own[0].extras}==${choice.value}`] }) }, t("use")))] : []));
}

// Project page

const shut = (dep, latest) => latest?.held.includes(dep.range); // the project's own limit keeps the new version out
const placeName = (where) => where.startsWith("group:") ? `${t("group")} ${where.slice(6)}` : where.startsWith("extra:") ? `${t("extra")} ${where.slice(6)}` : "";

function addCard() {
  const places = [...new Set(["", "group:dev", ...view.details.dependencies.map((d) => d.where)])], key = [isChinese(), view.path, ...places].join("\n");
  if (view.addCard?.key === key) return view.addCard.node; // drawn again: keep what the user typed and chose
  const input = el("input", { id: "add-name", placeholder: t("packageHint"), ariaLabel: t("addPackage"), autocomplete: "off", spellcheck: false });
  const where = el("select", { ariaLabel: t("group") }, places.map((p) => el("option", { value: p }, placeName(p) || t("normalPlace"))));
  const found = el("div");
  let timer, turn = 0;
  input.addEventListener("input", () => {
    clearTimeout(timer);
    const mine = ++turn, name = input.value.trim().match(/^[A-Za-z0-9][A-Za-z0-9._-]*/)?.[0];
    if (!name) { found.replaceChildren(); return; }
    timer = setTimeout(async () => {
      let info = null;
      try { info = await ask("pypi", { name }); } catch { return; }
      if (mine !== turn) return;
      found.replaceChildren(el("div", { className: "found" }, info
        ? el("div", {}, el("b", {}, info.name), ` ${info.version} `, el("span", { className: "soft" }, `· ${info.versions[0]?.date ?? ""} · ${info.license}`), el("p", { className: "soft" }, info.summary))
        : el("span", { className: "warn" }, t("notFound"))));
    }, 350);
  });
  const node = el("section", { className: "card" }, el("form", { className: "body", onsubmit: async (e) => {
    e.preventDefault();
    const typed = input.value;
    const packages = input.value.trim().split(/\s+(?=[A-Za-z])/).filter(Boolean);
    if (!packages.length) return;
    const job = await run("add", { path: view.path, where: where.value, packages });
    if (job?.code === 0 && input.value === typed) { input.value = ""; found.replaceChildren(); }
  } }, el("div", { className: "add" }, input, where, el("button", { className: "main" }, t("add"))), found));
  view.addCard = { key, node };
  return node;
}

function sizeCard() {
  const own = new Set(view.details.dependencies.map((d) => normal(d.name))), items = view.details.packages.filter((p) => p.size > 0);
  if (!items.length) return null;
  const map = el("div", { id: "map" }), total = items.reduce((s, p) => s + p.size, 0);
  const draw = () => map.replaceChildren(...treemap(items, map.clientWidth, map.clientHeight).filter((b) => b.w > 2 && b.h > 2).map(({ item, x, y, w, h }) => {
    const label = `${item.name} ${item.version} · ${bytes(item.size)} · ${Math.round((item.size / total) * 100)}%`;
    const fits = w > item.name.length * 7 + 14 && h > 24;
    return el("div", { className: `${own.has(normal(item.name)) ? "direct" : "brought"}${fits ? " named" : ""}`, style: `left:${x}px;top:${y}px;width:${w}px;height:${h}px`,
      onclick: () => packageDialog(item), onmousemove: (e) => tip(label, e), onmouseleave: () => { $("tip").hidden = true; } },
    fits ? el("b", {}, item.name) : null, fits && h > 42 ? el("br") : null, fits && h > 42 ? bytes(item.size) : null);
  }));
  new ResizeObserver(draw).observe(map);
  return el("section", { className: "card" }, el("header", {}, el("h2", {}, t("sizes")), el("span", { className: "soft" }, bytes(total)), el("span", { className: "space" }),
    el("span", { className: "legend" }, el("span", {}, el("i", { style: "background:var(--direct)" }), t("direct")), el("span", {}, el("i", { style: "background:var(--brought)" }), t("brought")))),
  el("div", { className: "body" }, map));
}
function tip(text, event) {
  const box = $("tip");
  box.textContent = text; box.hidden = false;
  box.style.left = `${Math.min(event.clientX + 12, innerWidth - box.offsetWidth - 8)}px`; box.style.top = `${event.clientY + 16}px`;
}

function packagesCard() {
  const d = view.details, own = new Map(), rows = [];
  for (const dep of d.dependencies) own.set(normal(dep.name), [...(own.get(normal(dep.name)) || []), dep]);
  const seen = new Set();
  for (const p of d.packages) { rows.push({ p, deps: own.get(normal(p.name)) || [] }); seen.add(normal(p.name)); }
  for (const [name, deps] of own) if (!seen.has(name)) rows.push({ p: { name: deps[0].name, version: "", needs: [], size: 0, installed: "" }, deps });
  const newer = (p) => view.outdated?.[normal(p.name)];
  const kinds = { all: () => true, direct: (r) => r.deps.length, brought: (r) => !r.deps.length, outdated: (r) => newer(r.p) };
  const shown = rows.filter(kinds[view.only]).sort((a, b) => (b.deps.length > 0) - (a.deps.length > 0) || normal(a.p.name).localeCompare(normal(b.p.name)));
  const holes = (p) => (view.holes || []).filter((h) => h.name === normal(p.name));
  const versionCell = (p, dep) => {
    const latest = newer(p), found = holes(p);
    return el("td", {}, p.version || "–", latest ? el("span", { className: "new" }, ` → ${latest.latest}`) : null, !p.installed && d.environment ? el("span", { className: "tag" }, t("notInstalled")) : null,
      found.length ? el("div", { className: "bad", title: found.map((h) => `${h.id} ${h.summary}`).join("\n") }, `⚠ ${found.length} ${t("holes")}`, holeFix(found)) : null,
      dep && shut(dep, latest) ? el("div", { className: "warn" }, `${t("held")} ${dep.range}`) : null);
  };
  const actions = (p, dep) => {
    const latest = newer(p), buttons = [];
    if (dep && shut(dep, latest)) dep.marker || buttons.push(el("button", { onclick: () => run("add", { path: view.path, where: dep.where, packages: [`${dep.name}${dep.extras}>=${latest.latest}`] }) }, t("raise")));
    else if (latest) buttons.push(el("button", { onclick: () => careful(d.path, () => run("upgrade", { path: d.path, name: p.name })) }, t("upgrade")));
    if (dep) buttons.push(" ", el("button", { className: "danger", onclick: () => careful(d.path, () => run("remove", { path: d.path, where: dep.where, name: dep.name })) }, t("remove")));
    return el("td", { className: "actions" }, d.managed ? buttons : null);
  };
  const body = shown.flatMap(({ p, deps }) => (deps.length ? deps : [null]).map((dep) => el("tr", {},
    el("td", {}, el("button", { className: "name", onclick: () => packageDialog(p) }, p.name), dep?.extras ? el("span", { className: "soft" }, dep.extras) : null, dep?.where ? el("span", { className: "tag" }, placeName(dep.where)) : null),
    versionCell(p, dep), el("td", { className: "mono soft" }, dep ? dep.range : ""), el("td", { className: "number" }, p.size ? bytes(p.size) : ""), actions(p, dep))));
  const count = (kind) => rows.filter(kinds[kind]).length;
  return el("section", { className: "card" }, el("header", {}, el("div", { className: "switch" }, ["all", "direct", "brought", "outdated"].map((kind) =>
    el("button", { ariaPressed: String(view.only === kind), onclick: () => { view.only = kind; drawProject(); } }, `${t(kind)} `, kind !== "outdated" || view.outdated ? String(count(kind)) : view.outdated === null ? spinner() : "–"))),
  el("span", { className: "space" }), d.managed && count("outdated") ? el("button", { onclick: () => careful(d.path, () => run("upgrade-all", { path: d.path })) }, t("upgradeAll")) : null),
  body.length ? el("div", { className: "scroll" }, el("table", {}, el("thead", {}, el("tr", {}, el("th", {}, t("package")), el("th", {}, t("version")), el("th", {}, t("range")), el("th", { className: "number" }, t("size")), el("th"))), el("tbody", {}, body)))
    : el("div", { className: "empty" }, view.only === "outdated" && view.outdated ? t("upToDate") : t("none")));
}
const newest = (versions) => versions.sort((a, b) => a.localeCompare(b, "en", { numeric: true })).at(-1);
// One version that closes every hole, or nothing when a hole has no fix yet.
function holeFix(found) {
  if (found.some((h) => !h.fixed.length)) return null;
  return el("span", { className: "soft" }, ` · ${t("fixedIn")} ${newest(found.map((h) => newest(h.fixed)))}`);
}

function drawProject() {
  const d = view.details, checked = view.holes !== null, focused = document.activeElement?.id === "add-name";
  $("tip").hidden = true;
  const check = el("button", { disabled: view.checking || !d.locked, onclick: securityCheck }, view.checking ? t("checking") : t("check"));
  $("main").replaceChildren(el("div", { className: "top" },
    el("div", {}, el("h1", {}, d.name), d.description ? el("p", {}, d.description) : null, el("div", { className: "facts" }, d.version ? el("span", {}, `v${d.version}`) : null,
      el("span", {}, d.python ? `Python ${d.python}` : t("noEnvironment")), d.requires ? el("span", {}, `requires-python ${d.requires}`) : null, el("code", {}, d.path),
      checked ? el("span", { className: view.holes.length ? "bad" : "new" }, view.holes.length ? `⚠ ${view.holes.length} ${t("holes")}` : `✓ ${t("safe")}`) : null)),
    d.managed ? [check, el("button", { className: d.environment ? "" : "main", title: t("syncHint"), onclick: () => careful(d.path, () => run("sync", { path: d.path })) }, t("sync"))] : null),
  ...[d.problem ? failure({ message: d.problem }) : !d.managed ? el("p", { className: "card body warn", style: "padding:11px 15px" }, t("notManaged")) : !d.locked ? el("p", { className: "card body warn", style: "padding:11px 15px" }, t("noLock")) : null,
    view.problem ? failure(view.problem) : null, d.managed ? addCard() : null, sizeCard(), packagesCard()].filter(Boolean));
  if (focused) $("add-name")?.focus();
}

async function securityCheck() {
  const mine = visit;
  Object.assign(view, { holes: null, problem: null, checking: true }); drawProject();
  let holes = null, problem = null;
  try { holes = await ask("audit", { path: view.path }); } catch (error) { problem = error; }
  if (mine === visit) { Object.assign(view, { holes, problem, checking: false }); drawProject(); }
}

async function openProject(path) {
  const mine = ++visit;
  if (view.path !== path) { // the last project must not stay there: its buttons would still work
    view.only = "all";
    $("main").replaceChildren(el("div", { className: "empty" }, spinner()));
  }
  Object.assign(view, { page: "project", path, outdated: null, holes: null, checking: false, problem: null });
  drawSide();
  let details;
  try { details = await ask("project", { path }); } catch (error) { if (mine === visit) $("main").replaceChildren(failure(error)); return; }
  if (mine !== visit) return; // checked before anything is kept
  view.details = details;
  drawProject();
  let outdated = false, problem = null; // false: not known
  if (view.details.locked) try { outdated = await ask("outdated", { path }); } catch (error) { problem = error; }
  if (mine !== visit) return;
  Object.assign(view, { outdated, problem });
  drawProject();
}

// The other pages

function table(heads, rows) {
  return el("div", { className: "scroll" }, el("table", {}, el("thead", {}, el("tr", {}, heads.map((h) => el("th", {}, h)))), el("tbody", {}, rows)));
}
const pageTop = (title, text, ...buttons) => el("div", { className: "top" }, el("div", {}, el("h1", {}, title), el("p", { className: "soft" }, text)), buttons);

function toolsPage(tools) {
  const input = el("input", { placeholder: t("toolHint"), ariaLabel: t("installTool"), spellcheck: false });
  return [pageTop(t("tools"), t("toolText"), tools.some((x) => x.latest) ? el("button", { onclick: () => run("tool-upgrade-all") }, t("upgradeAll")) : null),
    el("section", { className: "card" }, el("form", { className: "body add", onsubmit: (e) => { e.preventDefault(); if (input.value.trim()) run("tool-install", { name: input.value.trim() }); } }, input, el("button", { className: "main" }, t("install")))),
    el("section", { className: "card" }, tools.length ? table([t("package"), t("version"), t("commands"), ""], tools.map((x) => el("tr", {}, el("td", {}, el("b", {}, x.name)),
      el("td", {}, x.version, x.latest ? el("span", { className: "new" }, ` → ${x.latest}`) : null), el("td", { className: "mono soft" }, x.commands.join(", ")),
      el("td", { className: "actions" }, x.latest ? el("button", { onclick: () => run("tool-upgrade", { name: x.name }) }, t("upgrade")) : null, " ",
        el("button", { className: "danger", onclick: () => confirmThen(`${t("confirmUninstall")} ${x.name}`, x.commands.join(", "), t("uninstall"), () => run("tool-uninstall", { name: x.name })) }, t("uninstall")))))) : el("div", { className: "empty" }, t("noTools")))];
}

function pythonsPage({ installed, available }) {
  const title = (p) => el("td", {}, el("b", {}, `${p.implementation === "cpython" ? "Python" : p.implementation} ${p.version}`), p.variant && p.variant !== "default" ? el("span", { className: "tag" }, p.variant) : null);
  return [pageTop(t("pythons"), t("pythonText")),
    el("section", { className: "card" }, el("header", {}, el("h2", {}, t("installed"))), table([t("version"), t("path"), ""], installed.map((p) => el("tr", {}, title(p), el("td", { className: "mono soft" }, p.path),
      el("td", { className: "actions" }, p.managed ? el("button", { className: "danger", onclick: () => confirmThen(`${t("confirmUninstall")} ${p.version}`, p.path, t("uninstall"), () => run("python-uninstall", { version: p.key })) }, t("uninstall")) : el("span", { className: "soft" }, t("system"))))))),
    el("section", { className: "card" }, el("header", {}, el("h2", {}, t("available"))), table([t("version"), "", ""], available.map((p) => el("tr", {}, title(p), el("td", { className: "mono soft" }, p.key),
      el("td", { className: "actions" }, el("button", { onclick: () => run("python-install", { version: p.key }) }, t("install")))))))];
}

function diskPage({ cache, environments }) {
  const total = environments.reduce((s, e) => s + e.size, 0), most = environments[0]?.size || 1;
  const forget = (e) => confirmThen(`${t("confirmDelete")} ${e.name}`, `${bytes(e.size)}. ${t(e.locked ? "confirmLock" : "confirmNoLock")}`, t("deleteEnvironment"), async () => {
    try { await send("delete-environment", { path: e.project }); } catch (error) { showOutput({ command: "", output: error.message, code: 1 }); }
    await reload();
  });
  return [pageTop(t("disk"), t("diskText")),
    el("section", { className: "card" }, el("header", {}, el("h2", {}, t("cache")), el("b", {}, bytes(cache.size)), el("code", { className: "soft" }, cache.path), el("span", { className: "space" }),
      el("button", { onclick: () => run("cache-prune") }, t("prune")), el("button", { className: "danger", onclick: () => confirmThen(t("clean"), t("confirmClean"), t("clean"), () => run("cache-clean")) }, t("clean")))),
    el("section", { className: "card" }, el("header", {}, el("h2", {}, t("environments")), el("b", {}, `${bytes(total)} ${t("total")}`), el("span", { className: "space" }), el("span", { className: "soft" }, t("shared"))),
      environments.length ? table([t("project"), t("size"), "", "Python", t("used"), ""], environments.map((e) => el("tr", {}, el("td", { title: e.project }, el("button", { className: "name", onclick: () => openProject(e.project) }, e.name)),
        el("td", { className: "number" }, bytes(e.size)), el("td", { style: "width:32%" }, el("div", { className: "bar", style: `width:${(e.size / most) * 100}%` })), el("td", {}, e.python), el("td", {}, new Date(e.changed * 1000).toLocaleDateString(isChinese() ? "zh-CN" : "en-GB")),
        el("td", { className: "actions" }, el("button", { className: "danger", onclick: () => forget(e) }, t("deleteEnvironment")))))) : el("div", { className: "empty" }, t("none")))];
}

const pages = { tools: toolsPage, pythons: pythonsPage, disk: diskPage };
async function openPage(name) {
  const mine = ++visit, same = view.page === name;
  Object.assign(view, { page: name, path: "" });
  drawSide();
  if (!same) $("main").replaceChildren(el("div", { className: "empty" }, spinner()));
  try {
    const answer = await ask(name);
    if (mine === visit) $("main").replaceChildren(...pages[name](answer));
  } catch (error) { if (mine === visit) $("main").replaceChildren(failure(error)); }
}

// Frame

function drawSide() {
  $("projects-title").textContent = t("projects"); $("folders").textContent = t("folders"); $("filter").placeholder = t("filter"); $("filter").ariaLabel = t("filter");
  $("language").textContent = t("other"); $("theme").textContent = document.documentElement.dataset.theme === "dark" ? t("light") : t("dark");
  $("nav").replaceChildren(...Object.keys(pages).map((name) => el("button", { "aria-current": view.page === name ? "page" : null, onclick: () => openPage(name) }, t(name))));
  const wanted = $("filter").value.toLowerCase();
  if (!view.projects) { $("projects").replaceChildren(el("div", { className: "empty" }, spinner(), " ", t("looking"))); return; }
  $("projects").replaceChildren(...(view.projects.length ? view.projects.filter((p) => `${p.name} ${p.path}`.toLowerCase().includes(wanted)).map((p) =>
    el("button", { "aria-current": view.path === p.path ? "page" : null, title: p.path, onclick: () => openProject(p.path) }, el("span", {}, p.name),
      el("small", {}, [p.python ? `Python ${p.python}` : t("noEnvironment"), `${p.direct} ${t("packages")}`].join(" · ")))) : [el("div", { className: "empty" }, t("noProjects"))]));
}
async function loadProjects() { view.projects = await ask("projects"); drawSide(); }
async function firstPage() {
  if (view.projects.length) return openProject(view.projects[0].path);
  visit++;
  Object.assign(view, { page: "", path: "" });
  drawSide();
  $("main").replaceChildren(el("div", { className: "empty" }, t("noProjects"), el("p", {}, el("button", { className: "main", onclick: () => foldersDialog() }, t("addFolder")))));
}
async function reload() {
  drawSide();
  try { await loadProjects(); } catch (error) { $("main").replaceChildren(failure(error)); return; }
  if (view.projects.some((p) => p.path === view.path)) await openProject(view.path); else if (view.page in pages) await openPage(view.page); else await firstPage();
}

document.documentElement.dataset.theme = localStorage.theme || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
$("filter").addEventListener("input", drawSide);
$("folders").onclick = () => foldersDialog();
$("console-close").onclick = () => { $("console").hidden = true; };
$("theme").onclick = () => { document.documentElement.dataset.theme = localStorage.theme = document.documentElement.dataset.theme === "dark" ? "light" : "dark"; drawSide(); };
$("language").onclick = async () => { switchLanguage(); document.documentElement.lang = isChinese() ? "zh" : "en"; await reload(); };
document.documentElement.lang = isChinese() ? "zh" : "en";
drawSide();
try {
  const state = await ask("state");
  view.folders = state.folders; $("uv-version").textContent = `uv ${state.uv}`;
  await loadProjects();
  await firstPage();
} catch (error) { $("projects").replaceChildren(); $("main").replaceChildren(failure(error)); }
