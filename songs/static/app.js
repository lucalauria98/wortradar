"use strict";

const $app = document.getElementById("app");
const $worker = document.getElementById("worker");
let pollTimer = null;
let keyHandler = null;

const STATUS = {
  pending: ["Suche Text", "busy"],
  lyrics: ["Text gefunden", "busy"],
  missing: ["Keine Lyrics", "warn"],
  translating: ["Übersetzung", "busy"],
  ready: ["Bereit", "ok"],
  error: ["Fehler", "err"],
};
const SOURCE = {
  lrclib: "LRCLIB",
  "musicbrainz+lrclib": "MusicBrainz + LRCLIB",
  "lrclib-popular": "LRCLIB (häufigster Interpret)",
  ytmusic: "YouTube Music",
  manual: "selbst eingefügt",
};

let LANG_NAMES = {};
api("/languages").then((l) => (LANG_NAMES = l)).catch(() => {});

// --- helpers ------------------------------------------------------------------

async function api(path, opts = {}) {
  const res = await fetch("api" + path, {
    headers: { "Content-Type": "application/json" },
    ...opts,
    body: opts.body ? JSON.stringify(opts.body) : undefined,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || res.statusText);
  return data;
}

function h(html) {
  const t = document.createElement("template");
  t.innerHTML = html.trim();
  return t.content;
}

function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
}

// **bold** in the fixed role explanations, everything else escaped
function md(text) {
  return esc(text).replace(/\*\*(.+?)\*\*/g, "<b>$1</b>");
}

function markWord(line, start, end) {
  return esc(line.slice(0, start)) + "<mark>" + esc(line.slice(start, end)) + "</mark>" + esc(line.slice(end));
}

function chip(status) {
  const [label, cls] = STATUS[status] || [status, ""];
  const spinner = cls === "busy" ? '<span class="spin">◌</span>' : "";
  return `<span class="chip ${cls}">${spinner}${label}</span>`;
}

function bar(pct) {
  return `<div class="bar" title="${pct} % verstanden"><span style="width:${pct}%"></span></div>`;
}

function stats(p) {
  if (!p || !p.cards) return "";
  return `<div class="stats">
    <span><b>${p.understood} %</b> verstanden</span>
    <span><b>${p.known}</b> gelernt</span>
    <span><b>${p.learning}</b> in Arbeit</span>
    <span><b>${p.new}</b> neu</span>
    <span><b>${p.due}</b> fällig</span>
  </div>`;
}

// Hintergrund-Tabs fragen den Server nicht ab (spart Datenbank-Abfragen), beim Zurückkehren sofort aktualisieren.
const pageVisible = () => document.visibilityState === "visible";

function setPoll(fn, ms = 3000) {
  clearInterval(pollTimer);
  pollTimer = fn ? setInterval(() => { if (pageVisible()) fn(); }, ms) : null;
}

function setKeys(fn) {
  if (keyHandler) document.removeEventListener("keydown", keyHandler);
  keyHandler = fn;
  if (fn) document.addEventListener("keydown", fn);
}

async function refreshWorker() {
  try {
    const s = await api("/status");
    if (s.error || !s.llm_ok) {
      $worker.hidden = false;
      $worker.className = "worker err";
      $worker.textContent = "⚠ " + (s.error || s.llm);
    } else if (s.task) {
      $worker.hidden = false;
      $worker.className = "worker";
      $worker.innerHTML = `<span class="spin">◌</span> ${esc(s.task)}`;
    } else {
      $worker.hidden = true;
    }
  } catch {
    $worker.hidden = false;
    $worker.className = "worker err";
    $worker.textContent = "⚠ Server nicht erreichbar";
  }
}
setInterval(() => { if (pageVisible()) refreshWorker(); }, 5000);
document.addEventListener("visibilitychange", () => { if (pageVisible()) refreshWorker(); });
refreshWorker();

// --- adding songs: search or streaming link ------------------------------------

const adderState = {}; // per page: typed text, results, what was added (survives re-renders)
const isLink = (t) => /^\s*(https?:\/\/|spotify:)/.test(t);

function adderHtml(langOptions) {
  return `<form class="adder card">
      <input name="q" placeholder="Song oder Interpret suchen – oder Link einfügen (Spotify, Apple Music, YouTube, Deezer)" autocomplete="off">
      ${langOptions ? `<select name="lang" aria-label="Zielsprache">${langOptions}</select>` : ""}
      <button class="primary" type="submit">Hinzufügen</button>
    </form>
    <div class="adder-msg"></div>
    <div class="results"></div>`;
}

function bindAdder(root, key, { playlistId = null, onAdded }) {
  const st = (adderState[key] ||= { q: "", results: [], added: {} });
  const f = root.querySelector("form.adder");
  const res = root.querySelector(".results");
  const msg = root.querySelector(".adder-msg");
  const lang = () => (f.lang ? f.lang.value : "de");
  f.q.value = st.q;
  let timer = null;

  const show = () => {
    if (!st.results.length) { res.innerHTML = st.q && !isLink(st.q) && st.searched ? `<p class="muted small-text">Nichts gefunden.</p>` : ""; return; }
    res.innerHTML = `<div class="card"><ul class="songs results-list">${st.results.map((r, i) => `
      <li class="row">
        ${r.cover ? `<img class="cover" src="${esc(r.cover)}" alt="">` : `<span class="cover"></span>`}
        <div class="grow"><b>${esc(r.title)}</b>
          <div class="muted small-text ellipsis">${esc(r.artist || "")}${r.album ? " · " + esc(r.album) : ""}</div></div>
        ${st.added[i] ? `<span class="chip ok">✓ hinzugefügt</span>` : `<button class="small" data-pick="${i}">+ Hinzufügen</button>`}
      </li>`).join("")}</ul>
      <button class="link small-text" data-clear>Suche schließen</button></div>`;
  };
  const search = async () => {
    st.q = f.q.value.trim();
    st.added = {};
    if (isLink(st.q) || st.q.length < 2) { st.results = []; st.searched = false; show(); return; }
    try { st.results = await api(`/search?q=${encodeURIComponent(st.q)}`); st.searched = true; }
    catch (err) { msg.innerHTML = `<p class="error-box">${esc(err.message)}</p>`; return; }
    show();
  };
  show();
  f.q.addEventListener("input", () => { st.q = f.q.value; clearTimeout(timer); timer = setTimeout(search, 350); });
  f.addEventListener("submit", async (e) => {
    e.preventDefault();
    const q = f.q.value.trim();
    if (!q) return;
    if (!isLink(q)) { search(); return; }
    const btn = f.querySelector("button");
    btn.disabled = true;
    msg.innerHTML = `<p class="muted small-text"><span class="spin">◌</span> Link wird gelesen …</p>`;
    try {
      const out = await api("/add", { method: "POST", body: { input: q, target_lang: lang(), playlist_id: playlistId } });
      st.q = ""; st.results = [];
      onAdded(out);
    } catch (err) {
      msg.innerHTML = `<p class="error-box">${esc(err.message)}</p>`;
      btn.disabled = false;
    }
  });
  res.addEventListener("click", async (e) => {
    if (e.target.closest("[data-clear]")) { st.q = ""; st.results = []; st.searched = false; f.q.value = ""; show(); return; }
    const b = e.target.closest("[data-pick]");
    if (!b) return;
    const i = Number(b.dataset.pick);
    const r = st.results[i];
    b.disabled = true;
    try {
      const out = await api("/add", { method: "POST", body: {
        ref: { title: r.title, artist: r.artist, isrc: r.isrc, source: r.source, source_id: r.source_id, cover: r.cover, album: r.album },
        target_lang: lang(), playlist_id: playlistId } });
      st.added[i] = true;
      show();
      onAdded(out, true);
    } catch (err) {
      b.disabled = false;
      msg.innerHTML = `<p class="error-box">${esc(err.message)}</p>`;
    }
  });
}

// --- views --------------------------------------------------------------------

async function viewHome() {
  const [lists, langs] = await Promise.all([api("/playlists"), api("/languages")]);
  const options = Object.entries(langs)
    .map(([k, v]) => `<option value="${k}" ${k === "de" ? "selected" : ""}>${esc(v)}</option>`)
    .join("");
  const items = lists.length
    ? lists.map((pl) => {
        const c = pl.counts || {};
        const busy = (c.pending || 0) + (c.lyrics || 0) + (c.translating || 0);
        return `<div class="card stack">
          <div class="row">
            <div class="grow">
              <a class="song-title" href="#/p/${pl.id}">${esc(pl.title || "Playlist wird gelesen …")}</a>
              <div class="muted small-text">${pl.songs} Songs · Ziel: ${esc(langs[pl.target_lang] || pl.target_lang)}</div>
            </div>
            <a class="btn small primary" href="#/l/playlist:${pl.id}">Lernen</a>
          </div>
          <div class="row small-text">
            ${c.ready ? `<span class="chip ok">${c.ready} bereit</span>` : ""}
            ${busy ? `<span class="chip busy"><span class="spin">◌</span>${busy} in Arbeit</span>` : ""}
            ${c.missing ? `<span class="chip warn">${c.missing} ohne Lyrics</span>` : ""}
            ${c.error ? `<span class="chip err">${c.error} Fehler</span>` : ""}
            ${pl.status === "error" ? `<span class="chip err">${esc(pl.error)}</span>` : ""}
          </div>
          ${pl.progress && pl.progress.cards ? bar(pl.progress.understood) + stats(pl.progress) : ""}
        </div>`;
      }).join("")
    : `<p class="muted">Noch nichts da. Such oben einen Song oder füge einen Link zu einem Song oder einer Playlist ein.</p>`;

  $app.replaceChildren(h(`
    <h1>Lieder verstehen, Wort für Wort</h1>
    <p class="sub">Song suchen oder Link einfügen – Einzelsong oder ganze Playlist. Jedes Wort wird zur Lernkarte.</p>
    ${adderHtml(options)}
    <p style="margin:18px 0 0"><a class="btn small" href="#/klein">Kleine Wörter (si, che, di …) – Rollen im Überblick</a></p>
    <h2>Deine Sammlungen</h2>
    <div class="stack">${items}</div>
  `));

  bindAdder($app, "home", {
    onAdded: (out, fromSearch) => {
      if (out.kind === "collection" && !fromSearch) location.hash = `#/p/${out.playlist_id}`;
      else viewHome();
    },
  });
  const busy = lists.some((pl) => pl.status === "new" || ["pending", "lyrics", "translating"].some((s) => pl.counts?.[s]));
  setPoll(busy ? () => { if (document.activeElement?.name !== "q") route(true); } : null, 4000);
}

async function viewPlaylist(id, isPoll) {
  const pl = await api(`/playlists/${id}`);
  const open = new Set([...$app.querySelectorAll(".paste:not([hidden])")].map((el) => el.dataset.song));
  const drafts = Object.fromEntries([...$app.querySelectorAll(".paste textarea")].map((t) => [t.closest(".paste").dataset.song, t.value]));
  if (isPoll && (open.size || document.activeElement?.tagName === "TEXTAREA" || document.activeElement?.name === "q")) return; // don't disturb typing

  const songs = pl.songs.map((s) => {
    const p = s.progress;
    const artist = s.original_artist ? esc(s.original_artist) : s.status === "missing" ? "" : esc(s.performer || "");
    const src = s.lyrics_source ? ` · ${SOURCE[s.lyrics_source] || s.lyrics_source}` : "";
    const lang = s.source_lang ? ` · ${LANG_NAMES[s.source_lang] || s.source_lang}` : "";
    const canLearn = p && p.cards > 0;
    return `<li>
      <div class="row">
        <span class="pos">${s.position}</span>
        ${s.cover ? `<img class="cover" src="${esc(s.cover)}" alt="">` : ""}
        <div class="grow">
          <a class="song-title" href="#/s/${s.id}">${esc(s.title)}</a>
          <div class="muted small-text ellipsis">${artist}${src}${lang}</div>
        </div>
        ${chip(s.status)}
        ${canLearn ? `<a class="btn small" href="#/l/song:${s.id}">Lernen</a>` : ""}
        ${s.status === "missing" ? `<button class="small" data-paste="${s.id}">Text einfügen</button>` : ""}
        <button class="link" data-remove="${s.id}" title="Aus der Sammlung entfernen">✕</button>
      </div>
      ${canLearn ? `<div class="row small-text" style="margin:6px 0 0 38px"><div class="grow">${bar(p.understood)}</div><span class="muted">${p.understood} %${p.due ? ` · ${p.due} fällig` : ""}</span></div>` : ""}
      ${s.error ? `<p class="error-box" style="margin:8px 0 0 38px">${esc(s.error)} <button class="link" data-retry="${s.id}">Erneut versuchen</button></p>` : ""}
      ${s.status === "missing" ? `<div class="paste" data-song="${s.id}" hidden>
        <textarea placeholder="Songtext hier einfügen …"></textarea>
        <div class="row" style="margin-top:8px"><button class="primary small" data-confirm="${s.id}">Bestätigen</button><button class="link" data-paste="${s.id}">Abbrechen</button></div>
      </div>` : ""}
    </li>`;
  }).join("");

  const missing = pl.songs.filter((s) => s.status === "missing").length;
  $app.replaceChildren(h(`
    <a class="back" href="#/">← Übersicht</a>
    <h1>${esc(pl.title || "Playlist wird gelesen …")}</h1>
    ${pl.status === "error" ? `<p class="error-box">${esc(pl.error)}</p>` : ""}
    <div class="card stack">
      <div class="row"><div class="grow">${bar(pl.progress?.understood || 0)}</div>
      <a class="btn small primary" href="#/l/playlist:${pl.id}">Alle Songs lernen</a></div>
      ${stats(pl.progress)}
      ${missing ? `<p class="small-text muted">⚠ ${missing} ${missing === 1 ? "Song" : "Songs"} ohne geprüfte Lyrics – Text einfügen, dann „Bestätigen“.</p>` : ""}
      <div class="row"><a class="small-text" href="#/klein/${pl.id}">Kleine Wörter dieser Sammlung</a>
        <span class="grow"></span><button class="link small-text" data-delete>Sammlung löschen</button></div>
    </div>
    <h2>Songs</h2>
    ${pl.status === "new" ? "" : adderHtml(null)}
    <div class="card" style="margin-top:10px"><ul class="songs">${songs || `<li class="muted">${pl.status === "new" ? "Playlist wird gelesen …" : "Noch keine Songs – oben suchen oder Link einfügen."}</li>`}</ul></div>
  `));
  if (pl.status !== "new") bindAdder($app, `p:${id}`, { playlistId: id, onAdded: () => viewPlaylist(id) });

  for (const sid of open) {
    const box = $app.querySelector(`.paste[data-song="${sid}"]`);
    if (box) { box.hidden = false; box.querySelector("textarea").value = drafts[sid] || ""; }
  }
  $app.onclick = async (e) => {
    const t = e.target.closest("button");
    if (!t) return;
    if (t.dataset.paste) {
      const box = $app.querySelector(`.paste[data-song="${t.dataset.paste}"]`);
      box.hidden = !box.hidden;
      if (!box.hidden) box.querySelector("textarea").focus();
    } else if (t.dataset.confirm) {
      const box = $app.querySelector(`.paste[data-song="${t.dataset.confirm}"]`);
      t.disabled = true;
      try {
        await api(`/songs/${t.dataset.confirm}/lyrics`, { method: "PUT", body: { text: box.querySelector("textarea").value } });
        box.hidden = true;
        viewPlaylist(id);
      } catch (err) { alert(err.message); t.disabled = false; }
    } else if (t.dataset.retry) {
      await api(`/songs/${t.dataset.retry}/retry`, { method: "POST" });
      viewPlaylist(id);
    } else if (t.dataset.remove) {
      if (confirm("Song aus dieser Sammlung entfernen? Er bleibt im Katalog, dein Lernstand bleibt erhalten.")) {
        await api(`/playlists/${id}/songs/${t.dataset.remove}`, { method: "DELETE" });
        viewPlaylist(id);
      }
    } else if (t.hasAttribute("data-delete")) {
      if (confirm("Sammlung wirklich löschen? Die Songs bleiben im Katalog, dein Lernstand bleibt erhalten.")) {
        await api(`/playlists/${id}`, { method: "DELETE" });
        location.hash = "#/";
      }
    }
  };
  const busy = pl.status === "new" || pl.songs.some((s) => ["pending", "lyrics", "translating"].includes(s.status));
  setPoll(busy ? () => viewPlaylist(id, true) : null, 3000);
}

async function viewSong(id, tab = "text") {
  const [d, w] = await Promise.all([api(`/songs/${id}`), api(`/songs/${id}/words`)]);
  const s = d.song;
  const stateCls = { 1: "learning", 2: "known", 3: "learning" };
  const stateName = { 0: "neu", 1: "in Arbeit", 2: "gelernt", 3: "in Arbeit" };

  const lines = d.lines.map((l) => {
    let html = "", pos = 0;
    for (const wd of l.words) {
      html += esc(l.text.slice(pos, wd.char_start));
      html += `<span class="w ${stateCls[wd.state] || ""}" data-m="${esc(wd.meaning || "…")}">${esc(wd.surface)}</span>`;
      pos = wd.char_end;
    }
    html += esc(l.text.slice(pos));
    return `<div class="lyric" data-line="${l.id}">
      <div class="orig">${html}</div>
      <div class="row tr-row"><div class="tr grow">${esc(l.translation || "")}</div>
        ${l.translation ? `<button class="link small-text" data-edit-line="${l.id}" title="Zeilenübersetzung korrigieren">✎</button>` : ""}</div>
      <div class="edit" data-line-form="${l.id}" hidden>
        <input value="${esc(l.translation || "")}" aria-label="Übersetzung der Zeile">
        <div class="row"><button class="small primary" data-save-line="${l.id}">Speichern</button><button class="link" data-cancel>Abbrechen</button></div>
      </div>
    </div>`;
  }).join("");

  const words = w.words.map((g, i) => `
    <li class="word-row" data-i="${i}" data-search="${esc((g.word + " " + (g.meaning || "") + " " + (g.lemma || "")).toLowerCase())}">
      <div class="row">
        <span class="dot s${g.state}" title="${stateName[g.state] || "neu"}"></span>
        <div class="grow">
          <b>${esc(g.word)}</b> <span class="muted small-text">${g.count_word > g.count ? `${g.count} von ${g.count_word} Stellen` : g.count > 1 ? `×${g.count}` : ""}</span>
          — ${g.meaning ? esc(g.meaning) : '<span class="muted">wird übersetzt …</span>'}
          ${g.source === "user" ? '<span class="chip ok" title="von dir korrigiert">✎ korrigiert</span>' : ""}
          <div class="muted small-text">${[g.lemma && g.lemma.toLowerCase() !== g.word.toLowerCase() ? `Grundform: ${esc(g.lemma)}` : "", esc(g.note || "")].filter(Boolean).join(" · ")}</div>
          ${g.role ? `<div class="small-text"><span class="chip role">Rolle: ${esc(g.role)}</span></div>` : ""}
          ${g.grammar ? `<div class="grammar small-text">${esc(g.grammar)}</div>` : ""}
          ${g.phrase ? `<div class="phrase small-text">Teil von: ${esc(g.phrase)}</div>` : ""}
          <div class="muted small-text ellipsis">„${markWord(g.line, g.start, g.end)}“</div>
        </div>
        ${g.meaning ? `<button class="link" data-edit-word="${i}" title="Wort korrigieren">✎</button>` : ""}
      </div>
      <div class="edit" data-word-form="${i}" hidden>
        <label class="small-text muted">Bedeutung<input name="meaning" value="${esc(g.meaning || "")}"></label>
        <label class="small-text muted">Grundform<input name="lemma" value="${esc(g.lemma || "")}"></label>
        <label class="small-text muted">Notiz<input name="note" value="${esc(g.note || "")}"></label>
        <label class="small-text muted">Redewendung (z. B. „intorno a me = um mich herum“)<input name="phrase" value="${esc(g.phrase || "")}"></label>
        <div class="row"><button class="small primary" data-save-word="${i}">Speichern</button><button class="link" data-cancel>Abbrechen</button>
        ${g.count > 1 ? `<span class="muted small-text">gilt für alle ${g.count} Stellen</span>` : ""}</div>
      </div>
    </li>`).join("");

  const cov = d.coverage;
  const covText = cov
    ? cov.complete
      ? `<span class="chip ok" title="Jedes Wort des Textes ist erfasst">✓ ${cov.mapped}/${cov.tokens} Wörter erfasst</span>`
      : `<span class="chip err">Abdeckung ${cov.mapped}/${cov.tokens}</span>`
    : "";

  $app.replaceChildren(h(`
    <a class="back" href="${s.playlist_id ? `#/p/${s.playlist_id}` : "#/"}">← ${esc(d.playlists?.[0]?.title || "Übersicht")}</a>
    <div class="row" style="align-items:baseline">
      <h1 class="grow">${esc(s.title)}</h1>
      <button class="link" data-edit-title title="Titel/Interpret bearbeiten">✎</button>
    </div>
    <p class="sub">${esc(s.original_artist || s.performer || "")}${s.lyrics_source ? " · Text: " + esc(SOURCE[s.lyrics_source] || s.lyrics_source) : ""}</p>
    <div class="edit" data-title-form hidden>
      <label class="small-text muted">Titel<input name="title" value="${esc(s.title)}"></label>
      <label class="small-text muted">Interpret<input name="artist" value="${esc(s.original_artist || s.performer || "")}"></label>
      <div class="row"><button class="small primary" data-save-title>Speichern</button><button class="link" data-cancel>Abbrechen</button>
      <span class="muted small-text">Gilt im gemeinsamen Katalog, für alle mit diesem Song</span></div>
    </div>
    <div class="row" style="flex-wrap:wrap">${chip(s.status)} ${covText}
      ${d.progress?.cards ? `<a class="btn small primary" href="#/l/song:${s.id}">Lernen</a>` : ""}
      <button class="small" id="replace">Text bearbeiten</button></div>
    ${s.error ? `<p class="error-box">${esc(s.error)}</p>` : ""}
    <div class="paste" id="pastebox" hidden>
      <textarea placeholder="Songtext hier einfügen …">${esc(s.lyrics || "")}</textarea>
      <div class="row" style="margin-top:8px"><button class="primary small" id="confirm">Bestätigen</button>
      <span class="muted small-text">Fehlende Zeilen ergänzen oder Fehler korrigieren. Die Wörter werden neu erfasst, deine Korrekturen und dein Lernstand bleiben.</span></div>
    </div>
    ${d.progress?.cards ? `<div class="card" style="margin-top:14px">${bar(d.progress.understood)}${stats(d.progress)}</div>` : ""}
    <div class="tabs" role="tablist">
      <a href="#/s/${id}" class="${tab === "text" ? "on" : ""}" role="tab">Text</a>
      <a href="#/s/${id}/w" class="${tab === "words" ? "on" : ""}" role="tab">Wörter <span class="muted">${w.distinct}</span></a>
    </div>
    <div ${tab === "text" ? "" : "hidden"}>
      <div class="legend"><span class="k">gelernt</span><span class="l">in Arbeit</span><span>neu</span> · Wort antippen für Bedeutung · ✎ Zeile korrigieren</div>
      <div class="card" style="margin-top:8px">${lines || '<p class="muted">Noch kein Text.</p>'}</div>
      <div class="tip card" id="tip" hidden></div>
    </div>
    <div ${tab === "words" ? "" : "hidden"}>
      <p class="muted small-text">${w.distinct} verschiedene Wörter · ${w.tokens} Wörter im Text · in der Reihenfolge ihres ersten Vorkommens.
        Fehlt ein Wort, fehlt es im Text – dann „Text bearbeiten“.</p>
      <input type="search" id="filter" placeholder="Wort oder Bedeutung suchen …" style="margin-bottom:8px">
      <div class="card"><ul class="songs words">${words || '<li class="muted">Noch keine Wörter.</li>'}</ul></div>
    </div>
  `));

  const closeForms = () => $app.querySelectorAll(".edit").forEach((f) => (f.hidden = true));
  $app.querySelector("#filter")?.addEventListener("input", (e) => {
    const q = e.target.value.trim().toLowerCase();
    $app.querySelectorAll(".word-row").forEach((r) => (r.hidden = q && !r.dataset.search.includes(q)));
  });
  $app.onclick = async (e) => {
    const wd = e.target.closest(".w");
    if (wd) {
      $app.querySelectorAll(".w.sel").forEach((x) => x.classList.remove("sel"));
      wd.classList.add("sel");
      const tip = $app.querySelector("#tip");
      tip.hidden = false;
      tip.innerHTML = `<b>${esc(wd.textContent)}</b> – ${esc(wd.dataset.m)}`;
      return;
    }
    const t = e.target.closest("button");
    if (!t) return;
    if (t.id === "replace") {
      const box = $app.querySelector("#pastebox");
      box.hidden = !box.hidden;
    } else if (t.id === "confirm") {
      t.disabled = true;
      try {
        await api(`/songs/${id}/lyrics`, { method: "PUT", body: { text: $app.querySelector("#pastebox textarea").value } });
        viewSong(id, tab);
      } catch (err) { alert(err.message); t.disabled = false; }
    } else if (t.dataset.cancel !== undefined) {
      closeForms();
    } else if (t.dataset.editTitle !== undefined) {
      closeForms();
      const f = $app.querySelector("[data-title-form]");
      f.hidden = false; f.querySelector("input").focus();
    } else if (t.dataset.saveTitle !== undefined) {
      const f = $app.querySelector("[data-title-form]");
      const val = (n) => f.querySelector(`[name=${n}]`).value;
      try {
        await api(`/songs/${id}`, { method: "PUT", body: { title: val("title"), artist: val("artist") } });
        viewSong(id, tab);
      } catch (err) { alert(err.message); }
    } else if (t.dataset.editLine) {
      closeForms();
      const f = $app.querySelector(`[data-line-form="${t.dataset.editLine}"]`);
      f.hidden = false; f.querySelector("input").focus();
    } else if (t.dataset.saveLine) {
      const f = $app.querySelector(`[data-line-form="${t.dataset.saveLine}"]`);
      await api(`/lines/${t.dataset.saveLine}/translation`, { method: "PUT", body: { text: f.querySelector("input").value, target_lang: d.target_lang } });
      viewSong(id, tab);
    } else if (t.dataset.editWord) {
      closeForms();
      const f = $app.querySelector(`[data-word-form="${t.dataset.editWord}"]`);
      f.hidden = false; f.querySelector("input").focus();
    } else if (t.dataset.saveWord) {
      const g = w.words[Number(t.dataset.saveWord)];
      const f = $app.querySelector(`[data-word-form="${t.dataset.saveWord}"]`);
      const val = (n) => f.querySelector(`[name=${n}]`).value;
      try {
        await api("/translations", { method: "PUT", body: { occurrence_ids: g.occurrence_ids, meaning: val("meaning"), lemma: val("lemma"), note: val("note"), phrase: val("phrase"), target_lang: d.target_lang } });
        viewSong(id, tab);
      } catch (err) { alert(err.message); }
    }
  };
  const busy = ["pending", "lyrics", "translating"].includes(s.status);
  setPoll(busy ? () => {
    const editing = !$app.querySelector("#pastebox").hidden || [...$app.querySelectorAll(".edit")].some((f) => !f.hidden)
      || document.activeElement?.id === "filter";
    if (!editing) viewSong(id, tab);
  } : null, 5000);
}

let lastLine = null; // line of the previous card, so the next one comes from another line

async function viewStudy(scope) {
  const d = await api(`/study/${scope}/next` + (lastLine ? `?avoid=${lastLine}` : ""));
  const [kind, id] = scope.split(":");
  const backHref = kind === "song" && d.card ? `#/s/${id}` : kind === "song" ? `#/s/${id}` : `#/p/${id}`;
  const p = d.progress || {};
  const head = `
    <a class="back" href="${backHref}">← zurück</a>
    <div class="row small-text muted"><div class="grow">${bar(p.understood || 0)}</div>
      <span>${p.understood || 0} % · ${p.new ?? 0} neu · ${p.due ?? 0} fällig</span></div>`;

  if (!d.card) {
    const e = d.empty || {};
    let body;
    if (e.reason === "empty") {
      body = `<div class="big">⏳</div><p>Für diesen Bereich gibt es noch keine Karten.<br>Die Übersetzung läuft vermutlich noch.</p>`;
    } else if (e.reason === "limit") {
      body = `<div class="big">🎯</div><p>Tageslimit für neue Wörter erreicht (${d.new_today}/${d.new_limit}).<br>${e.new_left} neue Wörter warten noch.</p>
        <button class="primary" id="more">+10 neue Wörter</button>`;
    } else {
      const next = e.next_due ? new Date(e.next_due).toLocaleString("de-DE", { weekday: "short", hour: "2-digit", minute: "2-digit" }) : null;
      body = `<div class="big">🎉</div><p>Alles erledigt!${next ? `<br><span class="muted">Nächste Wiederholung: ${next}</span>` : ""}</p>`;
    }
    $app.replaceChildren(h(`<div class="study">${head}<div class="card empty" style="margin-top:14px">${body}</div></div>`));
    $app.querySelector("#more")?.addEventListener("click", async () => { await api("/study/more-new", { method: "POST" }); viewStudy(scope); });
    setKeys(null);
    return;
  }

  const c = d.card;
  lastLine = c.line_id;
  const shownAt = Date.now();
  const others = c.other_meanings.length
    ? `<div>Andere Bedeutungen in deinen Songs:<ul>${c.other_meanings.map((o) =>
        `<li><b>${esc(o.meaning)}</b> – „${markWord(o.line, o.start, o.end)}“ <span class="muted">(${esc(o.song)})</span></li>`).join("")}</ul></div>`
    : "";
  const songsList = c.songs.length > 1 ? `<div style="margin-top:8px">Kommt vor in: ${c.songs.map(esc).join(" · ")}</div>` : "";
  // small words (si, che, di …): the role in this sentence is the answer, not a single loose translation
  const roleOthers = c.role && c.role.others?.length
    ? `<div>Andere Rollen von <b>${esc(c.word.toLowerCase())}</b> in deinen Songs:<ul>${c.role.others.map((o) =>
        `<li><b>${esc(o.title)}</b> – „${markWord(o.line, o.start, o.end)}“ <span class="muted">(${esc(o.song)})</span></li>`).join("")}</ul></div>`
    : "";
  const answerTop = c.role
    ? `<div class="meaning">${esc(c.role.title)}</div>
       <div class="role-explain">${md(c.role.explain)}</div>`
    : `<div class="meaning">${esc(c.meaning || "…")}</div>
       <div class="lemma">${c.lemma && c.lemma.toLowerCase() !== c.word.toLowerCase() ? `Grundform: <b>${esc(c.lemma)}</b>` : ""}</div>`;

  $app.replaceChildren(h(`<div class="study">${head}
    <div class="card flash" style="margin-top:14px">
      <div class="word">${esc(c.word)}</div>
      <div class="context">„${markWord(c.line, c.start, c.end)}“</div>
      <div class="muted small-text" style="margin-top:6px">${esc(c.song)}</div>
      <div class="answer" hidden>
        ${answerTop}
        ${c.grammar ? `<div class="grammar">${esc(c.grammar)}</div>` : ""}
        ${c.note ? `<div class="note">${esc(c.note)}</div>` : ""}
        ${c.phrase ? `<div class="phrase">Teil von: <b>${esc(c.phrase.split(" = ")[0])}</b> = ${esc(c.phrase.split(" = ").slice(1).join(" = "))}</div>` : ""}
        ${c.line_translation ? `<div class="line-tr">„${esc(c.line_translation)}“</div>` : ""}
        <div class="extra">${roleOthers}${others}${songsList}</div>
        <button class="link small-text" id="edit" style="margin-top:10px">✎ Übersetzung korrigieren</button>
        <div class="edit" hidden>
          <input id="e-meaning" value="${esc(c.meaning || "")}" placeholder="Bedeutung">
          <input id="e-note" value="${esc(c.note || "")}" placeholder="Notiz (optional)">
          <button class="small primary" id="save">Speichern</button>
        </div>
      </div>
    </div>
    <button class="primary reveal" id="reveal">Aufdecken</button>
    <div class="rate" hidden>
      ${[[1, "Nochmal"], [2, "Schwer"], [3, "Gut"], [4, "Einfach"]].map(([r, l]) =>
        `<button class="r${r}" data-rate="${r}">${l}<small>${esc(c.intervals[r])}</small></button>`).join("")}
    </div>
    <div class="kbd">Leertaste: aufdecken · 1–4: bewerten</div>
  </div>`));

  const reveal = () => {
    $app.querySelector(".answer").hidden = false;
    $app.querySelector(".rate").hidden = false;
    $app.querySelector("#reveal").hidden = true;
  };
  const rate = async (r) => {
    $app.querySelectorAll("[data-rate]").forEach((b) => (b.disabled = true));
    await api("/study/review", { method: "POST", body: { card_id: c.card_id, rating: r, song_id: kind === "song" ? id : c.song_id, duration_ms: Date.now() - shownAt } });
    viewStudy(scope);
  };
  $app.onclick = async (e) => {
    const t = e.target.closest("button");
    if (!t) return;
    if (t.id === "reveal") reveal();
    else if (t.dataset.rate) rate(Number(t.dataset.rate));
    else if (t.id === "edit") $app.querySelector(".edit").hidden = false;
    else if (t.id === "save") {
      await api(`/occurrences/${c.occurrence_id}/translation`, { method: "PUT",
        body: { meaning: $app.querySelector("#e-meaning").value, note: $app.querySelector("#e-note").value } });
      $app.querySelector(".meaning").textContent = $app.querySelector("#e-meaning").value;
      $app.querySelector(".edit").hidden = true;
    }
  };
  setKeys((e) => {
    if (e.target.tagName === "INPUT" || e.target.tagName === "TEXTAREA") return;
    const answered = !$app.querySelector(".answer").hidden;
    if (e.code === "Space" || e.key === "Enter") { e.preventDefault(); if (!answered) reveal(); else rate(3); }
    else if (answered && ["1", "2", "3", "4"].includes(e.key)) rate(Number(e.key));
  });
}

async function viewSmallWords(playlistId) {
  const d = await api(`/small-words${playlistId ? `?playlist_id=${playlistId}` : ""}`);
  const stateName = { 0: "neu", 1: "in Arbeit", 2: "gelernt", 3: "in Arbeit" };
  const words = d.words.map((w) => `
    <div class="card stack">
      <div class="row"><h2 style="margin:0" class="grow">${esc(w.word)}</h2><span class="muted small-text">${w.count}× in deinen Songs</span></div>
      <ul class="songs roles">${w.roles.map((r) => `
        <li>
          <div class="row"><span class="dot s${r.state}" title="${stateName[r.state] || "neu"}"></span>
            <div class="grow"><b>${esc(r.title)}</b> <span class="muted small-text">×${r.count}</span>
              <div class="small-text">${md(r.explain)}</div>
              <div class="muted small-text ellipsis">„${esc(r.example)}“</div></div></div>
        </li>`).join("")}</ul>
    </div>`).join("");
  $app.replaceChildren(h(`
    <a class="back" href="${playlistId ? `#/p/${playlistId}` : "#/"}">← zurück</a>
    <h1>Kleine Wörter</h1>
    <p class="sub">Wörter wie <i>si, che, di, ci</i> ändern ihre Bedeutung mit dem Satzbau. Hier siehst du ihre Rollen –
      mit Beispielen aus deinen Songs. Jede Rolle ist eine eigene Lernkarte.</p>
    <div class="legend"><span class="k">gelernt</span><span class="l">in Arbeit</span><span>neu</span></div>
    <div class="stack" style="margin-top:10px">${words || '<p class="muted">Noch keine – sie erscheinen, sobald Songs erfasst sind.</p>'}</div>
  `));
}

// --- router -------------------------------------------------------------------

async function route(isPoll = false) {
  const parts = location.hash.replace(/^#\/?/, "").split("/");
  if (!isPoll) { setPoll(null); setKeys(null); $app.onclick = null; window.scrollTo(0, 0); }
  try {
    if (parts[0] === "p") await viewPlaylist(parts[1], isPoll);
    else if (parts[0] === "s") await viewSong(parts[1], parts[2] === "w" ? "words" : "text");
    else if (parts[0] === "l") await viewStudy(decodeURIComponent(parts[1]));
    else if (parts[0] === "klein") await viewSmallWords(parts[1]);
    else await viewHome();
  } catch (err) {
    if (!isPoll) $app.replaceChildren(h(`<p class="error-box">${esc(err.message)}</p><p><a href="#/">Zur Übersicht</a></p>`));
  }
}
window.addEventListener("hashchange", () => route());
route();
