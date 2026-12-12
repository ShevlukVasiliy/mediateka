"use strict";
const $ = (id) => document.getElementById(id);
const esc = (s) =>
  String(s ?? "").replace(
    /[&<>"']/g,
    (x) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[x],
  );
const paths = {
  refresh: "M20 11a8 8 0 1 0-2 7M20 4v7h-7",
  search: "M17 10a7 7 0 1 0-14 0 7 7 0 1 0 14 0M15 15l6 6",
  gear: "M9 3l.6-1h4.8L15 5l2 1 3-1 2 4-2 2v2l2 2-2 4-3-1-2 1-.6 3H9.6L9 19l-2-1-3 1-2-4 2-2v-2L2 9l2-4 3 1 2-1zM16 12a4 4 0 1 0-8 0 4 4 0 1 0 8 0",
  filter:
    "M3 7h4m4 0h10M3 17h10m4 0h4M11 7a2 2 0 1 0-4 0 2 2 0 1 0 4 0M17 17a2 2 0 1 0-4 0 2 2 0 1 0 4 0",
  more: "M4 12h.4M12 12h.4M20 12h.4",
  close: "M6 6l12 12M18 6L6 18",
  down: "M12 3v12m-5-5 5 5 5-5M3 16v4h18v-4",
  copy: "M8 8h12v13H8zM4 16H3V3h12v1",
  chain: "M9 15l6-6M11 6l2-2a5 5 0 0 1 7 7l-3 3M13 18l-2 2a5 5 0 0 1-7-7l3-3",
  music: "M3 10v4M7.5 6v12M12 3v18M16.5 8v8M21 10v4",
  disc: "M22 12a10 10 0 1 0-20 0 10 10 0 1 0 20 0M15 12a3 3 0 1 0-6 0 3 3 0 1 0 6 0",
};
const icon = (k) =>
  `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="${k === "more" ? 3.6 : 1.8}" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${paths[k]}"/></svg>`;
document
  .querySelectorAll("[data-icon]")
  .forEach((el) => el.insertAdjacentHTML("afterbegin", icon(el.dataset.icon)));
let api,
  prefs,
  account = {},
  artists = [],
  visible = [],
  results = [],
  selected = new Set(),
  picked = new Map();
let scanning = true,
  checking = false,
  stopping = false,
  timer,
  saveTimer,
  taskRows = [],
  view = "",
  scanError = "";
function note(msg) {
  if (!msg) return;
  const el = $("modal").open ? $("notice") : $("toast");
  el.textContent = msg;
  el.hidden = false;
  if (el.id === "toast") {
    clearTimeout(timer);
    timer = setTimeout(() => (el.hidden = true), 5000);
  }
}
window.addEventListener("unhandledrejection", (e) => note(e.reason?.message || String(e.reason)));
function modal(title, html, key = "") {
  view = key;
  $("modalTitle").textContent = title;
  $("content").innerHTML = html;
  $("notice").hidden = true;
  $("content").scrollTop = 0;
  if (!$("modal").open) $("modal").showModal();
}
function dismiss() {
  $("modal").close();
}
$("close").onclick = dismiss;
$("modal").onclose = () => (view = "");
const checked = (b) => (b ? "checked" : "");
const button = (id, label) => `<button id="${id}">${label}</button>`;
const action = (id, label) =>
  `<div class="actions"><button class="primary" id="${id}">${label}</button></div>`;
function empty(title, detail = "") {
  $("results").innerHTML =
    `<div class="empty">${icon("music")}<h2>${esc(title)}</h2><p>${esc(detail)}</p></div>`;
}
function controls() {
  $("all").disabled = !visible.length;
  const count = visible.filter((a) => selected.has(a.key)).length;
  $("all").checked = count > 0 && count === visible.length;
  $("all").indeterminate = count > 0 && count < visible.length;
  $("reset").disabled = !selected.size;
  $("run").disabled = scanning || !selected.size || stopping;
  $("rescan").disabled = scanning || checking;
  $("filters").disabled = checking;
  $("links").disabled = scanning || !!scanError;
  $("artists").inert = checking;
  $("all").disabled ||= checking;
  $("reset").disabled ||= checking;
  if (!checking && !scanning) {
    $("summary").textContent = scanError
      ? "Ошибка чтения"
      : selected.size
        ? `Выбрано исполнителей · ${selected.size}`
        : `Исполнителей · ${artists.length}`;
  }
}
function list() {
  const query = $("search").value.toLocaleLowerCase().trim();
  visible = artists.filter((a) => !a.excluded && a.name.toLocaleLowerCase().includes(query));
  $("artists").innerHTML =
    visible
      .map(
        (a, i) =>
          `<label class="artist" title="${esc(a.name)}"><input type="checkbox" data-row="${i}" ${checked(selected.has(a.key))}><span>${esc(a.name)}</span><small>${a.count}</small></label>`,
      )
      .join("") || '<p class="muted" style="padding:10px">Ничего не найдено</p>';
  controls();
}
function remember() {
  clearTimeout(saveTimer);
  saveTimer = setTimeout(() => api.save({ selected: [...selected] }), 160);
}
$("search").oninput = list;
$("artists").onchange = (e) => {
  const key = visible[e.target.dataset.row].key;
  e.target.checked ? selected.add(key) : selected.delete(key);
  controls();
  remember();
};
$("all").onchange = (e) => {
  for (const a of visible) e.target.checked ? selected.add(a.key) : selected.delete(a.key);
  list();
  remember();
};
$("reset").onclick = () => {
  selected.clear();
  list();
  remember();
};
function adopt(rows) {
  artists = rows;
  selected = new Set(rows.filter((a) => !a.excluded && selected.has(a.key)).map((a) => a.key));
  list();
}
async function scan() {
  scanning = true;
  scanError = "";
  results = [];
  picked.clear();
  selection();
  controls();
  $("summary").textContent = "Читаю медиатеку…";
  empty("Обновляю медиатеку", "Читаю названия и номера треков");
  try {
    adopt(await api.scan());
    if (artists.length) empty("Проверьте релизы", "Выберите исполнителей слева и нажмите «Проверить».");
    else empty("Музыка не найдена", "Проверьте папку медиатеки в настройках.");
  } catch (e) {
    scanError = e.message;
    adopt([]);
    empty("Не удалось прочитать медиатеку", scanError);
  } finally {
    scanning = false;
    controls();
  }
}
$("rescan").onclick = scan;
function cover(uri) {
  const src = String(uri || "")
    .replace("%%", "100x100")
    .replace(/^https:\/\//, "");
  return `<div class="cover">${icon("disc")}${/^avatars\.(mds\.)?yandex\.(net|ru)\//.test(src) ? `<img alt="" loading="lazy" src="https://${esc(src)}" onerror="this.remove()">` : ""}</div>`;
}
function available(m) {
  return !m.missing_tracks.length || m.missing_tracks.some((t) => t.available);
}
function album(m) {
  const tracks = m.missing_tracks;
  const details = tracks.length
    ? `<details><summary>${m.partial ? `Есть ${m.tracks - tracks.length} из ${m.tracks}` : "Состав альбома"} · ${available(m) ? "не хватает " + tracks.length : "недоступно"}</summary>
    ${tracks.map((t) => `<div class="track">${t.disc}.${t.number}　${esc(t.title)}${t.available ? "" : " · недоступен"}</div>`).join("")}</details>`
    : "";
  return `<div class="album">
    <input type="checkbox" data-pick="${+m.id}" aria-label="Выбрать ${esc(m.title)}" ${checked(picked.has(+m.id))} ${available(m) ? "" : "disabled"}>
    ${cover(m.cover)}<div class="grow">
    <button class="albumTitle" title="${esc(m.title)}" data-visit="album" data-id="${+m.id}">${esc(m.title)}</button>
    <div class="muted">${esc(m.date)} · ${esc(m.type)}${m.tracks ? " · " + Number(m.tracks) + " тр." : ""}</div>${details}</div>
    <button class="link" data-get="${+m.id}" ${available(m) ? "" : "disabled"}>${m.partial ? "Докачать" : "Скачать"}</button></div>`;
}
const albums = new Map();
function append(row) {
  const index = results.push(row) - 1;
  row.missing.forEach((m) => albums.set(+m.id, m));
  const head = row.artist_id
    ? `<button title="${esc(row.name)}" data-visit="artist" data-id="${+row.artist_id}">${esc(row.name)}</button>`
    : `<h3>${esc(row.name)}</h3>`;
  const content = row.error
    ? `<p class="error">${esc(row.error)}</p>`
    : !row.found
      ? '<p class="muted">Исполнитель не найден в Яндекс Музыке</p>'
      : row.missing.map(album).join("") || '<p class="muted">Все релизы на месте</p>';
  $("results").insertAdjacentHTML(
    "beforeend",
    `<section><div class="artistHead">${head}${row.missing.length ? `<button class="link" data-group="${index}">Выбрать все</button>` : ""}</div>${content}</section>`,
  );
}
$("run").onclick = async () => {
  if (checking) {
    stopping = true;
    $("run").textContent = "Остановка…";
    controls();
    return;
  }
  checking = true;
  controls();
  $("run").textContent = "Остановить";
  results = [];
  albums.clear();
  picked.clear();
  selection();
  const todo = artists.filter((a) => selected.has(a.key));
  const total = todo.length;
  const status = () =>
    ($("summary").textContent = `Проверено ${results.length} из ${total} · релизов ${albums.size}`);
  status();
  empty("Сверяю треклисты", "Получаю релизы из Яндекс Музыки");
  const opts = { since: prefs.since, no_remixes: prefs.no_remixes, no_singles: prefs.no_singles };
  async function worker() {
    while (todo.length && !stopping) {
      const a = todo.shift();
      let row;
      try {
        row = await api.check(a.key, opts);
      } catch (e) {
        row = { name: a.name, missing: [], error: e.message || String(e) };
      }
      if (!results.length) $("results").replaceChildren();
      append(row);
      status();
    }
  }
  try {
    await Promise.all(Array.from({ length: 4 }, worker));
  } finally {
    checking = stopping = false;
    $("run").textContent = "Проверить";
    controls();
    status();
  }
};
function selection() {
  document.querySelectorAll("[data-group]").forEach((btn) => {
    const items = results[+btn.dataset.group]?.missing.filter(available) || [];
    btn.disabled = !items.length;
    btn.textContent =
      items.length && items.every((m) => picked.has(+m.id)) ? "Снять выбор" : "Выбрать все";
  });
  $("selection").hidden = !picked.size;
  $("download").textContent = `Скачать · ${picked.size}`;
}
$("results").onchange = (e) => {
  const id = +e.target.dataset.pick;
  if (!id) return;
  e.target.checked ? picked.set(id, albums.get(id)) : picked.delete(id);
  document.querySelectorAll(`[data-pick="${id}"]`).forEach((el) => (el.checked = e.target.checked));
  selection();
};
$("results").onclick = (e) => {
  const btn = e.target.closest("button");
  if (!btn) return;
  const data = btn.dataset;
  if (data.visit) api.visit(data.visit, +data.id);
  if (data.get) enqueue([albums.get(+data.get)]);
  if (data.group) {
    const group = results[+data.group].missing.filter(available);
    const clear = group.every((m) => picked.has(+m.id));
    group.forEach((m) => (clear ? picked.delete(+m.id) : picked.set(+m.id, m)));
    btn.textContent = clear ? "Выбрать все" : "Снять выбор";
    document
      .querySelectorAll("[data-pick]")
      .forEach((el) => (el.checked = picked.has(+el.dataset.pick)));
    selection();
  }
};
async function enqueue(rows) {
  const items = typeof rows === "string" ? rows : rows.map(({ id, title }) => ({ id, title }));
  const count = await api.download(items, prefs.to_music);
  if (typeof rows !== "string") {
    rows.forEach((m) => picked.delete(+m.id));
    document
      .querySelectorAll("[data-pick]")
      .forEach((el) => (el.checked = picked.has(+el.dataset.pick)));
    selection();
  }
  dismiss();
  note(
    count ? `В очереди · ${count} → ${prefs.to_music ? "Apple Music" : prefs.dump}` : "Уже в очереди",
  );
  poll();
}
$("download").onclick = () => enqueue([...picked.values()]);
$("copy").onclick = async () =>
  note(await api.export([{ name: "", missing: [...picked.values()] }], true));
async function setMusic(e) {
  prefs.to_music = e.target.checked;
  $("music").checked = prefs.to_music;
  await api.save({ to_music: prefs.to_music });
}
$("music").onchange = setMusic;
$("links").onclick = () => {
  modal(
    "Скачать по ссылкам",
    `<p class="muted">Вставьте ссылки на альбомы или их номера, по одному на строку.</p>
  <textarea id="linkText" placeholder="https://music.yandex.ru/album/…" spellcheck="false"></textarea>
  <input hidden type="file" id="file" accept=".md,.txt,text/plain">
  <div class="line">${button("read", "Открыть файл…")}<label><input id="linkMusic" type="checkbox" ${checked(prefs.to_music)}>В Apple Music</label></div>${action("send", "Скачать")}`,
  );
  $("read").onclick = () => $("file").click();
  $("file").onchange = async (e) => {
    if (e.target.files.length) $("linkText").value = await e.target.files[0].text();
  };
  $("linkMusic").onchange = setMusic;
  $("send").onclick = () => enqueue($("linkText").value);
};
$("filters").onclick = () => {
  modal(
    "Фильтры",
    `<label><input id="remixes" type="checkbox" ${checked(prefs.no_remixes)}>Без ремиксов и версий</label>
  <label><input id="singles" type="checkbox" ${checked(prefs.no_singles)}>Без синглов</label>
  <label class="field">Начиная с года<input type="number" id="since" min="1900" max="2100" placeholder="За все годы" value="${esc(prefs.since)}"></label>
  ${action("apply", "Применить")}`,
  );
  $("apply").onclick = async () => {
    if (!$("since").reportValidity()) return;
    prefs = await api.save({
      since: $("since").value,
      no_remixes: $("remixes").checked,
      no_singles: $("singles").checked,
    });
    dismiss();
  };
};
const field = (key, title, value) =>
  `<div class="field">${title}<div class="line"><input aria-label="${title}" id="${key}" value="${esc(value)}"><button data-path="${key}">Выбрать…</button></div></div>`;
$("content").onclick = async (e) => {
  const id = e.target.dataset.path;
  if (id) {
    const path = await api.choose();
    if (path && $(id)) $(id).value = path;
  }
};
function accountText() {
  return account.login
    ? `${esc(account.login)} · ${account.plus ? "Плюс" : "без Плюса"}`
    : "Для загрузки нужен токен аккаунта с Плюсом";
}
$("prefs").onclick = () => {
  modal(
    "Настройки",
    `${field("library", "Медиатека", prefs.library)}${field("dump", "Папка загрузок", prefs.dump)}
  <label><input type="checkbox" id="auto" ${checked(prefs.to_music)}>Импортировать в Apple Music</label>
  <label class="field">Яндекс Музыка<input id="token" type="password" placeholder="Новый токен" autocomplete="off"></label>
  <p id="account" class="muted">${accountText()}</p>
  ${action("save", "Сохранить")}`,
  );
  $("save").onclick = async () => {
    const token = $("token").value.trim(),
      old = prefs.library;
    if (scanning || checking) {
      note("Дождитесь окончания проверки");
      return;
    }
    const values = {
      library: $("library").value.trim(),
      dump: $("dump").value.trim(),
      to_music: $("auto").checked,
    };
    if (token) account = await api.account(token);
    prefs = await api.save(values);
    $("music").checked = prefs.to_music;
    dismiss();
    if (prefs.library !== old) scan();
  };
};
$("more").onclick = () => {
  modal(
    "Другие действия",
    button("allLinks", "Скопировать все ссылки") +
      button("report", "Сохранить отчёт…") +
      button("exclude", "Исключения…") +
      button("maintain", "Обслуживание медиатеки…"),
  );
  $("allLinks").disabled = !results.length;
  $("report").disabled = !results.length;
  $("exclude").disabled = checking || scanning;
  for (const key of ["allLinks", "report"])
    $(key).onclick = async () => {
      const message = await api.export(results, key === "allLinks");
      dismiss();
      note(message);
    };
  $("exclude").onclick = async () => {
    const text = await api.exclusions();
    modal(
      "Исключения",
      `<p class="muted">Эти исполнители скрыты из списка. Укажите по одному имени в строке.</p>
    <textarea id="excluded" spellcheck="false">${esc(text)}</textarea>
    ${button("addSelected", "Добавить выбранных") + action("excludeSave", "Сохранить")}`,
    );
    $("addSelected").onclick = () => {
      const names = artists.filter((a) => selected.has(a.key)).map((a) => a.name);
      $("excluded").value = [...new Set([...$("excluded").value.split("\n"), ...names])]
        .filter(Boolean)
        .join("\n");
    };
    $("excludeSave").onclick = async () => {
      adopt(await api.exclusions($("excluded").value));
      remember();
      dismiss();
    };
  };
  $("maintain").onclick = maintenance;
};
function maintenance() {
  modal(
    "Обслуживание",
    `<select id="kind" aria-label="Действие"><option value="library">Сверить нумерацию в Apple Music</option>
  <option value="folder">Сверить нумерацию в папке</option><option value="fix">Исправить теги и обложки MP3</option></select>
  <div id="folderRow">${field("folder", "Папка", prefs.dump)}</div>
  <input id="artistFilter" placeholder="Все исполнители">
  <label id="dryRow"><input type="checkbox" id="dry" checked>Только проверить без изменений</label>
  <p id="warning" class="error" hidden>Будут изменены теги в медиатеке.</p>
  ${action("startJob", "Проверить")}`,
  );
  const update = () => {
    const library = $("kind").value === "library",
      fix = $("kind").value === "fix";
    $("folderRow").hidden = library;
    $("artistFilter").hidden = !library;
    $("dryRow").hidden = fix;
    $("warning").hidden = !fix && $("dry").checked;
    $("warning").textContent = library
      ? "Будут изменены номера треков в Apple Music."
      : "Будут изменены теги файлов в выбранной папке и её подпапках.";
    $("startJob").textContent = $("warning").hidden ? "Проверить" : "Применить изменения";
  };
  $("kind").onchange = $("dry").onchange = update;
  update();
  $("startJob").onclick = async () => {
    await api.service(
      $("kind").value,
      $("folder").value,
      $("dry").checked,
      $("artistFilter").value.trim(),
    );
    dismiss();
    note("Задача в очереди");
    poll();
  };
}
function drawJobs() {
  const open = new Set([...document.querySelectorAll(".job details[open]")].map((el) => el.dataset.log));
  $("jobs").innerHTML =
    taskRows
      .map(
        (j, i) => `<div class="job">
  <h3>${esc(j.title)}</h3><div class="${j.state === "error" ? "error" : "muted"}">${j.state === "queued" ? "В очереди" : esc(j.text) || "Выполняется…"}</div>
  ${j.state === "running" ? `<progress ${j.total ? `value="${j.done}" max="${j.total}"` : ""}></progress>` : ""}
  ${j.log?.length ? `<details data-log="${i}" ${open.has(String(i)) ? "open" : ""}><summary>Подробности</summary>${j.log.map(esc).join("<br>")}</details>` : ""}</div>`,
      )
      .join("") || '<p class="muted">Очередь пуста</p>';
}
let pollTimer;
async function poll(clear = false) {
  clearTimeout(pollTimer);
  const rows = await api.jobs(clear);
  const active = rows.filter((j) => ["running", "queued"].includes(j.state)).length;
  const errors = rows.filter((j) => j.state === "error").length;
  $("jobCount").textContent = active
    ? `· ${active}`
    : errors
      ? `· ошибок ${errors}`
      : rows.length
        ? "· готово"
        : "";
  taskRows = rows;
  if (view === "jobs") drawJobs();
  if (active) pollTimer = setTimeout(() => poll(), 800);
}
$("queue").onclick = () => {
  modal("Загрузки и задачи", `<div id="jobs"></div>${button("clear", "Убрать завершённые")}`, "jobs");
  drawJobs();
  $("clear").onclick = () => poll(true);
};
window.addEventListener(
  "pywebviewready",
  async () => {
    api = window.pywebview.api;
    prefs = await api.preferences();
    selected = new Set(prefs.selected);
    $("music").checked = prefs.to_music;
    api.account().then((a) => {
      account = a;
      if ($("account")) $("account").innerHTML = accountText();
    });
    scan();
  },
  { once: true },
);
