/* Lanzador — interfaz */
(function () {
  "use strict";
  const $ = (s, r = document) => r.querySelector(s);
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const COLORS = ["#fafbfc", "#161b1f", "#2a78d6", "#6250d6", "#d55181", "#e34948", "#eb6834", "#eda100", "#1baf7a", "#008300", "#025", "#050"];
  const standalone = matchMedia("(display-mode: standalone)").matches || navigator.standalone;

  let links = [], status = {}, editing = false, hasPin = false;

  // ---------- utilidades ----------
  async function api(path, body) {
    const opts = body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json", "X-Lanzador": "1" }, body: JSON.stringify(body) };
    const r = await fetch(path, opts);
    const j = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(j.error || `Error ${r.status}`);
    return j;
  }
  let toastT;
  function toast(msg, err = false) {
    const t = $("#toast");
    t.textContent = msg; t.className = "toast" + (err ? " err" : "");
    clearTimeout(toastT); toastT = setTimeout(() => t.classList.add("hidden"), err ? 5000 : 2200);
  }
  const resolve = (url) => url.replaceAll("{host}", location.hostname.includes(":") ? `[${location.hostname}]` : location.hostname);
  function luminance(hex) {
    let h = hex.replace("#", "");
    if (h.length === 3) h = h.split("").map((c) => c + c).join("");
    const n = parseInt(h.slice(0, 6), 16);
    return (0.299 * ((n >> 16) & 255) + 0.587 * ((n >> 8) & 255) + 0.114 * (n & 255)) / 255;
  }
  function iconHtml(l) {
    const bg = l.color || "#2a78d6";
    const inner = l.icon ? `<img src="/${esc(l.icon)}" alt="" loading="lazy">`
      : `<span class="letter" style="color:${luminance(bg) > .6 ? "#1c1c1e" : "#fff"}">${esc((l.name || "?").trim().charAt(0).toUpperCase())}</span>`;
    return `<div class="clip" style="background:${esc(bg)}">${inner}</div>`;
  }

  // ---------- reloj ----------
  function tick() {
    const d = new Date();
    $("#clock").textContent = d.toLocaleTimeString("es-ES", { hour: "2-digit", minute: "2-digit" });
    const f = d.toLocaleDateString("es-ES", { weekday: "long", day: "numeric", month: "long" });
    $("#date").textContent = f.charAt(0).toUpperCase() + f.slice(1);
    const h = d.getHours();
    $("#greet").textContent = h < 6 ? "Buenas noches" : h < 13 ? "Buenos días" : h < 21 ? "Buenas tardes" : "Buenas noches";
  }
  tick(); setInterval(tick, 10000);

  // ---------- render ----------
  function render() {
    document.body.classList.toggle("editing", editing);
    $("#edit").classList.toggle("hidden", editing);
    $("#done").classList.toggle("hidden", !editing);
    const groups = [];
    for (const l of links) {
      let g = groups.find((x) => x.name === (l.group || ""));
      if (!g) groups.push((g = { name: l.group || "", items: [] }));
      g.items.push(l);
    }
    if (!groups.length) groups.push({ name: "", items: [] });
    // el grupo sin nombre siempre primero
    groups.sort((a, b) => (a.name === "" ? 0 : 1) - (b.name === "" ? 0 : 1));
    const named = groups.some((g) => g.name);
    $("#groups").innerHTML = groups.map((g, gi) => `
      <section class="group" data-group="${esc(g.name)}">
        ${named && g.name ? `<h2>${esc(g.name)}</h2>` : ""}
        <div class="grid">
          ${g.items.map(tileHtml).join("")}
          ${editing && gi === 0 ? `<button class="tile add" id="add" style="background:none;border:0;cursor:pointer"><div class="tile-icon"><span>+</span></div><span class="name">Añadir</span></button>` : ""}
          ${!g.items.length && !editing ? `<div class="empty" style="grid-column:1/-1">Aún no hay apps. Pulsa el lápiz para añadir.</div>` : ""}
        </div>
      </section>`).join("");
    $("#group-list").innerHTML = [...new Set(links.map((l) => l.group).filter(Boolean))].map((g) => `<option value="${esc(g)}">`).join("");
    renderSummary();
  }
  function tileHtml(l) {
    const st = status[l.id];
    const cls = st ? (st.up ? "up" : "down") : "";
    const title = st ? (st.up ? "En marcha" : "No responde") : "Comprobando…";
    const tag = editing ? "div" : "a";
    const href = editing ? "" : `href="${esc(resolve(l.url))}" ${standalone ? "" : 'target="_blank" rel="noopener noreferrer"'}`;
    return `<${tag} class="tile ${cls}" data-id="${esc(l.id)}" ${href} title="${esc(l.name)} · ${title}">
      <div class="tile-icon">${iconHtml(l)}<span class="dot ${cls}"></span>
        <button class="del" data-del="${esc(l.id)}" aria-label="Quitar ${esc(l.name)}">−</button></div>
      <span class="name">${esc(l.name)}</span></${tag}>`;
  }
  function renderSummary() {
    const vals = links.map((l) => status[l.id]).filter(Boolean);
    const down = vals.filter((s) => !s.up).length;
    $("#summary").innerHTML = editing ? "Arrastra para ordenar"
      : !vals.length ? "Comprobando…"
      : down ? `<i style="background:var(--down)"></i>${down} sin responder`
      : `<i style="background:var(--up)"></i>Todo en marcha`;
  }
  function applyStatus() {
    document.querySelectorAll(".tile[data-id]").forEach((el) => {
      const st = status[el.dataset.id];
      if (!st) return;
      el.classList.toggle("up", st.up); el.classList.toggle("down", !st.up);
      const d = el.querySelector(".dot"); d.className = "dot " + (st.up ? "up" : "down");
      el.title = `${el.querySelector(".name").textContent} · ${st.up ? "En marcha" : "No responde"}`;
    });
    renderSummary();
  }

  async function load() {
    try {
      const j = await api("/api/links");
      links = j.links; editing = editing && j.editing; hasPin = j.has_pin;
      render();
    } catch (e) { toast(e.message, true); }
  }
  async function loadStatus() {
    try { status = await api("/api/status"); applyStatus(); } catch { /* sin conexión: se reintenta */ }
  }
  async function save(msg) {
    try { await api("/api/links", { links }); if (msg) toast(msg); setTimeout(loadStatus, 3000); }
    catch (e) { toast(e.message, true); if (/edición/.test(e.message)) { editing = false; render(); } }
  }

  // ---------- modo edición ----------
  $("#edit").onclick = async () => {
    const j = await api("/api/links").catch(() => ({}));
    if (j.editing) return enterEdit();
    $("#pin-err").textContent = hasPin ? "" : "Aún no hay PIN configurado en el servidor.";
    $("#pin").value = "";
    $("#pin-bg").classList.remove("hidden");
    setTimeout(() => $("#pin").focus(), 50);
  };
  $("#pin-cancel").onclick = () => $("#pin-bg").classList.add("hidden");
  $("#pin-form").onsubmit = async (e) => {
    e.preventDefault();
    try { await api("/api/pin", { pin: $("#pin").value }); $("#pin-bg").classList.add("hidden"); enterEdit(); }
    catch (err) { $("#pin-err").textContent = err.message; }
  };
  function enterEdit() { editing = true; render(); loadDiscover(); }
  $("#done").onclick = () => { editing = false; $("#discover").classList.add("hidden"); render(); };

  async function loadDiscover() {
    try {
      const items = await api("/api/discover");
      $("#discover").classList.toggle("hidden", !items.length || !editing);
      $("#disc-list").innerHTML = items.map((d) => `<li>
        <div class="t"><b>${esc(d.title)}</b><span>${esc(d.scheme)}://…:${d.port}</span></div>
        <button class="pill primary" data-disc="${d.port}">Añadir</button></li>`).join("");
      $("#disc-list").onclick = (e) => {
        const b = e.target.closest("[data-disc]"); if (!b) return;
        const d = items.find((x) => String(x.port) === b.dataset.disc);
        openSheet(null, { name: d.title, url: d.url, autoIcon: true });
      };
    } catch { $("#discover").classList.add("hidden"); }
  }

  // clics en la cuadrícula
  $("#groups").addEventListener("click", (e) => {
    if (!editing) return;
    if (suppressClick) { suppressClick = false; e.preventDefault(); return; }
    const del = e.target.closest("[data-del]");
    if (del) {
      const l = links.find((x) => x.id === del.dataset.del);
      if (l && confirm(`¿Quitar «${l.name}» del inicio?`)) { links = links.filter((x) => x !== l); render(); save("Quitada"); loadDiscover(); }
      return;
    }
    if (e.target.closest("#add")) return openSheet(null, {});
    const t = e.target.closest(".tile[data-id]");
    if (t) openSheet(links.find((x) => x.id === t.dataset.id));
  });

  // ---------- arrastrar para reordenar (ratón y táctil) ----------
  let drag = null, suppressClick = false;
  $("#groups").addEventListener("pointerdown", (e) => {
    if (!editing || e.button > 0 || e.target.closest(".del")) return;
    const tile = e.target.closest(".tile[data-id]"); if (!tile) return;
    drag = { tile, id: tile.dataset.id, x0: e.clientX, y0: e.clientY, started: false, pid: e.pointerId };
  });
  window.addEventListener("pointermove", (e) => {
    if (!drag || e.pointerId !== drag.pid) return;
    if (!drag.started) {
      if (Math.hypot(e.clientX - drag.x0, e.clientY - drag.y0) < 8) return;
      drag.started = true;
      const r = drag.tile.getBoundingClientRect();
      drag.dx = drag.x0 - r.left; drag.dy = drag.y0 - r.top;
      drag.ghost = drag.tile.cloneNode(true);
      drag.ghost.classList.add("ghost-drag"); drag.ghost.style.width = r.width + "px";
      document.body.append(drag.ghost); drag.tile.classList.add("dragging");
    }
    e.preventDefault();
    drag.ghost.style.left = e.clientX - drag.dx + "px"; drag.ghost.style.top = e.clientY - drag.dy + "px";
    const over = document.elementFromPoint(e.clientX, e.clientY);
    const target = over && over.closest(".tile[data-id]");
    if (target && target !== drag.tile) {
      const r = target.getBoundingClientRect();
      const after = e.clientX > r.left + r.width / 2;
      target.parentNode.insertBefore(drag.tile, after ? target.nextSibling : target);
    } else if (!target) {
      const sec = over && over.closest(".group");
      if (sec && drag.tile.closest(".group") !== sec) {
        const grid = sec.querySelector(".grid");
        grid.insertBefore(drag.tile, grid.querySelector("#add"));
      }
    }
  }, { passive: false });
  window.addEventListener("pointercancel", () => {
    if (drag && drag.started) { drag.ghost.remove(); drag.tile.classList.remove("dragging"); render(); }
    drag = null;
  });
  window.addEventListener("pointerup", (e) => {
    if (!drag || e.pointerId !== drag.pid) return;
    if (drag.started) {
      drag.ghost.remove(); drag.tile.classList.remove("dragging");
      suppressClick = true; setTimeout(() => (suppressClick = false), 50);
      // orden y grupo según dónde ha quedado cada icono
      const order = [];
      document.querySelectorAll(".group").forEach((sec) => sec.querySelectorAll(".tile[data-id]").forEach((t) => {
        const l = links.find((x) => x.id === t.dataset.id);
        if (l) { l.group = sec.dataset.group; order.push(l.id); }
      }));
      links.sort((a, b) => order.indexOf(a.id) - order.indexOf(b.id));
      render(); save();
    }
    drag = null;
  });
  // evita el scroll de la página mientras se arrastra en táctil
  document.addEventListener("touchmove", (e) => { if (drag && drag.started) e.preventDefault(); }, { passive: false });

  // ---------- ficha de edición ----------
  let current = null, draft = null;
  function openSheet(link, preset = {}) {
    current = link;
    draft = link ? { ...link } : { id: "", name: preset.name || "", url: preset.url || "http://{host}:", icon: "", color: "#2a78d6", group: "" };
    const f = $("#sheet");
    f.name.value = draft.name; f.url.value = draft.url; f.group.value = draft.group;
    $("#sheet-title").textContent = link ? "Editar app" : "Nueva app";
    $("#sh-del").classList.toggle("hidden", !link);
    $("#swatches").innerHTML = COLORS.map((c) => `<button type="button" data-c="${c}" style="background:${c}" aria-label="${c}"></button>`).join("");
    preview();
    $("#sheet-bg").classList.remove("hidden");
    $("#sugg-wrap").classList.add("hidden"); $("#sugg").innerHTML = ""; lastQ = "";
    suggestIcons(!link, preset.autoIcon);
    if (preset.autoIcon) return;
    else if (!link) setTimeout(() => f.name.focus(), 60);
  }
  function preview() {
    const f = $("#sheet");
    draft.name = f.name.value; draft.url = f.url.value.trim(); draft.group = f.group.value.trim();
    $("#pv-icon").innerHTML = iconHtml(draft);
    $("#pv-url").textContent = draft.url ? resolve(draft.url) : "";
    document.querySelectorAll("#swatches button").forEach((b) => b.classList.toggle("sel", b.dataset.c === draft.color));
  }
  $("#sheet").addEventListener("input", (e) => {
    preview();
    if (e.target.name === "name") { clearTimeout(suggT); suggT = setTimeout(() => suggestIcons(!current && !draft.icon), 300); }
  });

  // ---------- logos sugeridos del catálogo ----------
  let suggT, lastQ = "", suggItems = [];
  async function suggestIcons(auto = false, fallbackFetch = false) {
    const q = $("#sheet").name.value.trim();
    if (q === lastQ && !fallbackFetch) return;
    lastQ = q;
    try { suggItems = q.length >= 2 ? await api("/api/icon/suggest?q=" + encodeURIComponent(q)) : []; }
    catch { suggItems = []; }
    if ($("#sheet").name.value.trim() !== q) return;  // ya han seguido escribiendo
    $("#sugg-wrap").classList.toggle("hidden", !suggItems.length);
    $("#sugg").innerHTML = suggItems.map((s) => `<button type="button" data-logo="${esc(s.name)}" title="${esc(s.name)}">
      <span class="logo"><img src="${esc(s.preview)}" alt="" loading="lazy"></span><span>${esc(s.name)}</span></button>`).join("");
    const exact = suggItems.find((s) => s.exact);
    if (auto && exact) await useLogo(exact.name, true);
    else if (fallbackFetch) await fetchIcon();
  }
  async function useLogo(name, silent = false) {
    try {
      const j = await api("/api/icon/catalog", { name });
      draft.icon = j.icon;
      if (draft.color === "#2a78d6") draft.color = "#fafbfc";
      preview();
      document.querySelectorAll("#sugg button").forEach((b) => b.classList.toggle("sel", b.dataset.logo === name));
      if (!silent) toast("Logo aplicado");
    } catch (e) { if (!silent) toast(e.message, true); }
  }
  $("#sugg").onclick = (e) => { const b = e.target.closest("[data-logo]"); if (b) useLogo(b.dataset.logo); };
  $("#swatches").onclick = (e) => { const b = e.target.closest("[data-c]"); if (b) { draft.color = b.dataset.c; preview(); } };
  async function fetchIcon() {
    preview();
    if (!/^https?:\/\//.test(draft.url)) return toast("Pon primero la dirección", true);
    const b = $("#ic-fetch"); b.disabled = true; b.textContent = "Buscando…";
    try { const j = await api("/api/icon/fetch", { url: draft.url }); draft.icon = j.icon; if (luminance(draft.color) < .6 && draft.color === "#2a78d6") draft.color = "#fafbfc"; preview(); }
    catch (e) { toast(e.message, true); }
    b.disabled = false; b.textContent = "Buscar en la web";
  }
  $("#ic-fetch").onclick = fetchIcon;
  $("#ic-none").onclick = () => { draft.icon = ""; preview(); };
  $("#ic-upload").onchange = (e) => {
    const file = e.target.files[0]; if (!file) return;
    if (file.size > 1500000) return toast("Imagen demasiado grande (máx. 1,5 MB)", true);
    const rd = new FileReader();
    rd.onload = async () => {
      try { const j = await api("/api/icon/upload", { data: rd.result }); draft.icon = j.icon; preview(); }
      catch (err) { toast(err.message, true); }
    };
    rd.readAsDataURL(file); e.target.value = "";
  };
  const closeSheet = () => $("#sheet-bg").classList.add("hidden");
  $("#sh-cancel").onclick = closeSheet;
  $("#sheet-bg").addEventListener("click", (e) => { if (e.target.id === "sheet-bg") closeSheet(); });
  $("#pin-bg").addEventListener("click", (e) => { if (e.target.id === "pin-bg") $("#pin-bg").classList.add("hidden"); });
  $("#sh-del").onclick = () => {
    if (!current || !confirm(`¿Quitar «${current.name}» del inicio?`)) return;
    links = links.filter((l) => l !== current); closeSheet(); render(); save("Quitada"); loadDiscover();
  };
  $("#sheet").onsubmit = (e) => {
    e.preventDefault(); preview();
    if (!/^https?:\/\/.+/.test(draft.url)) return toast("La dirección debe empezar por http:// o https://", true);
    if (current) Object.assign(current, draft);
    else links.push({ ...draft, id: Math.random().toString(36).slice(2, 10) });
    closeSheet(); render(); save(current ? "Guardado" : "Añadida"); loadDiscover();
  };
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") { closeSheet(); $("#pin-bg").classList.add("hidden"); } });

  load().then(loadStatus);
  setInterval(loadStatus, 15000);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) loadStatus(); });
})();
