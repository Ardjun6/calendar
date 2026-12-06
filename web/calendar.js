// Agenda: a Google-Calendar-style calendar. Runs standalone on the web and
// framed inside RMD-orch (the Kalender view), where it talks to the app through
// postMessage for the AI (a local Claude), notifications, links and file saves.
(() => {
  const T = window.CalTime;
  const { F } = T;
  const cfg = window.CAL_CONFIG || {};
  const $ = (s, root = document) => root.querySelector(s);
  const HOUR = 48; // px per hour in day/week view
  const SNAP = 15; // minutes
  const MAX_CHIPS = 3;

  function el(tag, attrs = {}, ...kids) {
    const n = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) {
      if (v == null || v === false) continue;
      if (k === "class") n.className = v;
      else if (k === "style") n.style.cssText = v;
      else if (k.startsWith("on")) n.addEventListener(k.slice(2), v);
      else if (k in n && k !== "list") n[k] = v;
      else n.setAttribute(k, v);
    }
    for (const k of kids.flat()) if (k != null && k !== false) n.append(k instanceof Node ? k : String(k));
    return n;
  }

  // ---------- app bridge ----------
  const inApp = window.parent !== window;
  const pending = new Map();
  let callSeq = 0;
  function parentCall(type, payload) {
    return new Promise((resolve, reject) => {
      const id = ++callSeq;
      pending.set(id, { resolve, reject });
      window.parent.postMessage({ orchCalendar: type, id, payload }, "*");
    });
  }
  window.addEventListener("message", (e) => {
    const m = e.data;
    if (e.source !== window.parent || !m || m.orchCalendarReply == null) return;
    const p = pending.get(m.orchCalendarReply);
    if (!p) return;
    pending.delete(m.orchCalendarReply);
    m.ok ? p.resolve(m.result) : p.reject(new Error(m.error || "Onbekende fout"));
  });

  function toast(text, ms = 3500) {
    const t = $("#toast");
    t.textContent = text;
    t.hidden = false;
    clearTimeout(toast.timer);
    toast.timer = setTimeout(() => { t.hidden = true; }, ms);
  }

  // A small modal with buttons; resolves with the chosen value ("" on Esc).
  function choose(text, buttons) {
    const d = $("#confirm");
    $("#confirm-text").textContent = text;
    const menu = $("#confirm-buttons");
    menu.replaceChildren(...buttons.map(([value, label, cls]) => el("button", { value, class: cls || "" }, label)));
    d.returnValue = "";
    d.showModal();
    return new Promise((resolve) => d.addEventListener("close", () => resolve(d.returnValue), { once: true }));
  }

  // ---------- state ----------
  const S = {
    store: null,
    user: null,
    calendars: [],
    events: [],
    view: localStorage.getItem("rmdcal:view") || "week",
    cursor: T.startOfDay(new Date()),
    mini: T.startOfMonth(new Date()),
    search: "",
    hidden: new Set(JSON.parse(localStorage.getItem("rmdcal:hidden") || "[]")),
    drag: null,
  };

  const calById = (id) => S.calendars.find((c) => c.id === id);
  const myEmail = () => (S.user?.email || "").toLowerCase();
  const writable = (c) => c && (c.role === "owner" || c.role === "editor");
  const canEdit = (ev) => writable(calById(ev.calendar_id));
  const myInvite = (ev) => !calById(ev.calendar_id) && (ev.guests || []).find((g) => g.email.toLowerCase() === myEmail());
  const colorOf = (ev) => calById(ev.calendar_id)?.color || "#7986cb";
  const defaultCal = () => S.calendars.find((c) => c.role === "owner" && !S.hidden.has(c.id)) || S.calendars.find(writable);

  // ---------- boot ----------
  function applyTheme() {
    const saved = localStorage.getItem("rmdcal:theme");
    const param = new URLSearchParams(location.search).get("theme");
    const dark = saved ? saved === "dark" : param ? param === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
    document.documentElement.dataset.theme = dark ? "dark" : "light";
  }
  applyTheme();
  if (new URLSearchParams(location.search).has("embed")) document.documentElement.classList.add("embed");

  async function boot() {
    S.store = window.CalStore.create();
    let res;
    try { res = await S.store.init(); } catch (err) { res = { user: null }; $("#auth-error").textContent = err.message; }
    if (!res.user) return showAuth();
    S.user = res.user;
    S.readOnly = S.store.mode === "public";
    document.documentElement.classList.toggle("public", S.readOnly);
    S.store.onChange(() => reload());
    $("#auth").hidden = true;
    $("#cal").hidden = false;
    await reload();
    setupAccount();
    if (!S.readOnly) {
      startReminders();
      refreshAiBackends();
      setInterval(refreshAiBackends, 30000);
    }
  }

  // ---------- auth ----------
  let signingUp = false;
  function showAuth() {
    $("#auth").hidden = false;
    $("#cal").hidden = true;
  }
  $("#auth-toggle").addEventListener("click", () => {
    signingUp = !signingUp;
    $("#auth-submit").textContent = signingUp ? "Account maken" : "Inloggen";
    $("#auth-toggle").textContent = signingUp ? "Al een account? Inloggen" : "Nog geen account? Account maken";
    $("#auth-intro").textContent = signingUp ? "Maak een account. Je krijgt meteen een eigen agenda." : "Log in om je agenda te zien.";
    $("#auth-form").password.autocomplete = signingUp ? "new-password" : "current-password";
  });
  $("#auth-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const f = e.target;
    $("#auth-error").textContent = "";
    try {
      const res = signingUp ? await S.store.signUp(f.email.value, f.password.value) : await S.store.signIn(f.email.value, f.password.value);
      if (res.confirm) { $("#auth-error").textContent = "Bevestig je e-mailadres via de mail die je kreeg, en log daarna in."; return; }
      boot();
    } catch (err) {
      $("#auth-error").textContent = err.message;
    }
  });

  function setupAccount() {
    const btn = $("#account");
    if (S.readOnly) {
      const home = location.origin + location.pathname;
      $("#mode-note").replaceChildren(`Je kijkt mee met '${S.calendars[0]?.name || "agenda"}' (alleen lezen). `,
        el("a", { href: home }, "Inloggen of een eigen agenda maken"));
      return;
    }
    const local = S.store.mode === "local";
    btn.textContent = local ? "L" : (S.user.email || "?")[0].toUpperCase();
    btn.title = local ? "Lokale modus" : S.user.email;
    $("#mode-note").textContent = local
      ? "Lokale modus: je agenda staat alleen op dit apparaat. Accounts, delen en uitnodigingen werken zodra Supabase gekoppeld is."
      : `Ingelogd als ${S.user.email}`;
  }
  $("#account").addEventListener("click", (e) => {
    if (S.store.mode === "local") return toast($("#mode-note").textContent, 6000);
    showPopover(e.currentTarget.getBoundingClientRect(), [
      el("p", { class: "muted" }, S.user.email),
      el("button", { onclick: async () => { await S.store.signOut(); location.reload(); } }, "Uitloggen"),
    ]);
  });

  // ---------- data ----------
  async function reload() {
    try {
      [S.calendars, S.events] = await Promise.all([S.store.listCalendars(), S.store.listEvents()]);
    } catch (err) {
      toast(`Laden mislukt: ${err.message}`, 6000);
    }
    render();
  }

  function range() {
    const c = S.cursor;
    if (S.view === "day") return [c, T.addDays(c, 1)];
    if (S.view === "week") { const s = T.startOfWeek(c); return [s, T.addDays(s, 7)]; }
    if (S.view === "month") { const s = T.startOfWeek(T.startOfMonth(c)); return [s, T.addDays(s, 42)]; }
    return [c, T.addDays(c, 60)];
  }

  function visibleEvents() {
    const q = S.search.trim().toLowerCase();
    return S.events.filter((ev) => {
      const inv = myInvite(ev);
      if (inv) { if (inv.status === "declined") return false; }
      else if (!calById(ev.calendar_id) || S.hidden.has(ev.calendar_id)) return false;
      return !q || [ev.title, ev.location, ev.description].some((t) => (t || "").toLowerCase().includes(q));
    });
  }

  function occurrencesIn(from, to) {
    const out = [];
    for (const ev of visibleEvents()) out.push(...T.occurrences(ev, from, to));
    return out.sort((a, b) => a.start - b.start || (b.end - b.start) - (a.end - a.start));
  }

  // ---------- render ----------
  function render() {
    localStorage.setItem("rmdcal:view", S.view);
    $("#view").value = S.view;
    renderTitle();
    renderMini();
    renderCalendars();
    renderInvites();
    const main = $("#main");
    const keepScroll = $(".tg-scroll", main)?.scrollTop;
    main.replaceChildren();
    main.dataset.view = S.view;
    if (S.view === "day") renderTimeGrid(main, [S.cursor], keepScroll);
    else if (S.view === "week") renderTimeGrid(main, Array.from({ length: 7 }, (_, i) => T.addDays(T.startOfWeek(S.cursor), i)), keepScroll);
    else if (S.view === "month") renderMonth(main);
    else renderAgenda(main);
  }

  function renderTitle() {
    const c = S.cursor;
    let t;
    if (S.view === "day") t = F.full.format(c);
    else if (S.view === "week") {
      const s = T.startOfWeek(c), e = T.addDays(s, 6);
      t = s.getMonth() === e.getMonth() ? F.monthYear.format(s) : `${F.monthShort.format(s)} – ${F.monthShort.format(e)} ${e.getFullYear()}`;
    } else t = F.monthYear.format(c);
    $("#title").textContent = t;
    document.title = `Agenda · ${t}`;
  }

  function renderMini() {
    const box = $("#mini");
    const start = T.startOfWeek(S.mini);
    const today = new Date();
    const [vs, ve] = range();
    const busy = new Set(occurrencesIn(start, T.addDays(start, 42)).map((o) => T.ymd(o.start)));
    box.replaceChildren(
      el("div", { class: "mini-head" },
        el("span", {}, F.monthYear.format(S.mini)),
        el("button", { class: "icon small", "aria-label": "Vorige maand", onclick: () => { S.mini = T.addMonths(S.mini, -1); renderMini(); } }, "‹"),
        el("button", { class: "icon small", "aria-label": "Volgende maand", onclick: () => { S.mini = T.addMonths(S.mini, 1); renderMini(); } }, "›")),
      el("div", { class: "mini-grid" },
        ...["ma", "di", "wo", "do", "vr", "za", "zo"].map((d) => el("span", { class: "dow" }, d)),
        ...Array.from({ length: 42 }, (_, i) => {
          const d = T.addDays(start, i);
          const cls = ["day",
            d.getMonth() !== S.mini.getMonth() && "out",
            T.sameDay(d, today) && "today",
            T.sameDay(d, S.cursor) && "sel",
            S.view !== "agenda" && d >= vs && d < ve && "inrange",
            busy.has(T.ymd(d)) && "busy"].filter(Boolean).join(" ");
          return el("button", { class: cls, onclick: () => goto(d) }, d.getDate());
        })));
  }

  function renderCalendars() {
    const own = S.calendars.filter((c) => c.role === "owner");
    const shared = S.calendars.filter((c) => c.role !== "owner");
    const item = (c) => el("li", { style: `--c:${c.color}` },
      el("label", { title: c.owner_email ? `Van ${c.owner_email}` : c.name },
        el("input", { type: "checkbox", checked: !S.hidden.has(c.id), onchange: (e) => {
          e.target.checked ? S.hidden.delete(c.id) : S.hidden.add(c.id);
          localStorage.setItem("rmdcal:hidden", JSON.stringify([...S.hidden]));
          render();
        } }),
        el("span", { class: "name" }, c.name),
        c.owner_email && el("small", {}, c.owner_email)),
      c.role === "owner" && el("button", { class: "icon small", title: "Instellingen en delen", "aria-label": `Instellingen voor ${c.name}`, onclick: () => openCalDialog(c) }, "⋮"));
    $("#cals-own").replaceChildren(...own.map(item));
    $("#cals-shared").replaceChildren(...shared.map(item));
    $("#shared-section").hidden = !shared.length;
  }

  function renderInvites() {
    const invites = S.events.filter((ev) => myInvite(ev)?.status === "needsAction");
    $("#invites-section").hidden = !invites.length;
    $("#invites").replaceChildren(...invites.map((ev) => el("li", {},
      el("b", {}, ev.title), el("small", {}, ` ${F.dayMonth.format(T.parse(ev.start_at))} ${ev.all_day ? "" : F.time.format(T.parse(ev.start_at))}`),
      el("div", { class: "rsvp" }, ...rsvpButtons(ev)))));
  }

  function rsvpButtons(ev) {
    return [["accepted", "Ja"], ["tentative", "Misschien"], ["declined", "Nee"]].map(([st, label]) =>
      el("button", { class: myInvite(ev)?.status === st ? "on" : "", onclick: async () => {
        try { await S.store.respond(ev.id, st); hidePopover(); await reload(); } catch (err) { toast(err.message); }
      } }, label));
  }

  // ---------- day / week ----------
  function layoutColumn(items) {
    // Greedy columns per overlapping cluster, like Google: overlapping events share the width.
    const placed = [];
    let cluster = [], clusterEnd = 0;
    const flush = () => {
      const cols = [];
      for (const it of cluster) {
        let i = cols.findIndex((end) => end <= it.s);
        if (i < 0) { i = cols.length; cols.push(0); }
        cols[i] = it.e;
        it.col = i;
      }
      for (const it of cluster) { it.cols = cols.length; placed.push(it); }
      cluster = [];
    };
    for (const it of items) {
      if (cluster.length && it.s >= clusterEnd) flush();
      cluster.push(it);
      clusterEnd = Math.max(clusterEnd, it.e);
    }
    flush();
    return placed;
  }

  function renderTimeGrid(main, days, keepScroll) {
    const n = days.length;
    const from = days[0], to = T.addDays(days[n - 1], 1);
    const occs = occurrencesIn(from, to);
    const allDay = occs.filter((o) => o.ev.all_day || o.end - o.start >= T.DAY);
    const timed = occs.filter((o) => !allDay.includes(o));
    const today = new Date();
    const grid = `grid-template-columns: 56px repeat(${n}, minmax(0, 1fr))`;

    const head = el("div", { class: "tg-head", style: grid }, el("div", { class: "gutter" }),
      ...days.map((d) => el("button", { class: `dayhead${T.sameDay(d, today) ? " today" : ""}`, onclick: () => { S.view = "day"; goto(d); } },
        el("span", {}, F.weekday.format(d)), el("b", {}, d.getDate()))));

    const adRow = el("div", { class: "tg-allday", style: grid }, el("div", { class: "gutter" }, n === 1 ? "" : ""));
    days.forEach((d, i) => {
      const cell = el("div", { class: "adcell", ondblclick: () => openEditor({ start: d, end: T.addDays(d, 1), allDay: true }) });
      for (const o of allDay.filter((o) => o.start < T.addDays(d, 1) && o.end > d)) {
        // A multi-day bar is drawn once, in the first visible day, spanning its days.
        if (o.start >= d || i === 0) {
          const span = Math.min(n - i, Math.max(1, Math.ceil((Math.min(o.end, to) - Math.max(o.start, d)) / T.DAY)));
          cell.append(chip(o, true, span));
        } else cell.append(el("div", { class: "chip spacer" }));
      }
      adRow.append(cell);
    });

    const body = el("div", { class: "tg-body", style: grid });
    body.append(el("div", { class: "hours" }, ...Array.from({ length: 24 }, (_, h) => el("span", { style: `top:${h * HOUR}px` }, h ? `${T.pad(h)}:00` : ""))));
    days.forEach((d) => {
      const col = el("div", { class: `col${T.sameDay(d, today) ? " today" : ""}`, "data-day": T.ymd(d) });
      const dayEnd = T.addDays(d, 1);
      const items = timed.filter((o) => o.start < dayEnd && o.end > d).map((o) => {
        const s = Math.max(0, (Math.max(o.start, d) - d) / 60000);
        const e = Math.min(1440, (Math.min(o.end, dayEnd) - d) / 60000);
        return { o, s, e: Math.max(e, s + 20) };
      });
      for (const it of layoutColumn(items)) col.append(eventBlock(it));
      if (T.sameDay(d, today)) col.append(el("div", { class: "now", style: `top:${(today.getHours() * 60 + today.getMinutes()) / 60 * HOUR}px` }));
      body.append(col);
    });
    body.style.height = `${24 * HOUR}px`;
    body.addEventListener("pointerdown", gridPointerDown);

    const scroll = el("div", { class: "tg-scroll" }, body);
    main.append(el("div", { class: "tg" }, head, adRow, scroll));
    scroll.scrollTop = keepScroll ?? 7 * HOUR;
  }

  function timeLabel(o) {
    if (o.ev.all_day) return "Hele dag";
    return `${F.time.format(o.start)} – ${F.time.format(o.end)}`;
  }

  function eventBlock({ o, s, e, col, cols }) {
    const ev = o.ev;
    const short = e - s < 45;
    const inv = myInvite(ev);
    const node = el("div", {
      class: `ev${short ? " short" : ""}${inv?.status === "needsAction" ? " pending" : ""}${canEdit(ev) ? "" : " ro"}`,
      style: `--c:${colorOf(ev)};top:${s / 60 * HOUR}px;height:${Math.max(18, (e - s) / 60 * HOUR - 2)}px;left:calc(${col / cols * 100}% + 1px);width:calc(${100 / cols}% - ${cols > 1 ? 3 : 8}px)`,
      "data-key": o.key,
      title: `${ev.title}\n${timeLabel(o)}${ev.location ? `\n${ev.location}` : ""}`,
    }, el("b", {}, ev.title), short ? ` ${F.time.format(o.start)}` : el("span", {}, timeLabel(o)), !short && ev.location && el("span", {}, ev.location));
    if (canEdit(ev)) node.append(el("div", { class: "resize" }));
    node._occ = o;
    return node;
  }

  function chip(o, bar, span = 1) {
    const ev = o.ev;
    const isBar = bar || ev.all_day;
    const node = el("div", {
      class: `chip${isBar ? " bar" : ""}${myInvite(ev)?.status === "needsAction" ? " pending" : ""}`,
      style: `--c:${colorOf(ev)}${span > 1 ? `;width:calc(${span * 100}% + ${(span - 1) * 1}px)` : ""}`,
      draggable: canEdit(ev) ? "true" : null,
      title: `${ev.title} · ${timeLabel(o)}`,
      onclick: (e) => { e.stopPropagation(); showEventPopover(o, node); },
    }, !isBar && el("i", {}), !isBar && el("small", {}, F.time.format(o.start)), el("span", {}, ev.title));
    node.addEventListener("dragstart", (e) => { S.drag = { o }; e.dataTransfer.setData("text/plain", o.key); e.dataTransfer.effectAllowed = "move"; });
    return node;
  }

  // Pointer interactions in the time grid: drag empty space to create, drag an
  // event to move it (also to another day), drag its lower edge to resize, click to open.
  function gridPointerDown(e) {
    if (e.button !== 0) return;
    const body = e.currentTarget;
    const cols = [...body.querySelectorAll(".col")];
    const evNode = e.target.closest(".ev");
    const colNode = e.target.closest(".col");
    if (!colNode) return;
    const rect = body.getBoundingClientRect();
    const minutesAt = (y) => Math.max(0, Math.min(1440, Math.round(((y - rect.top) / HOUR * 60) / SNAP) * SNAP));
    const colAt = (x) => cols.find((c) => { const r = c.getBoundingClientRect(); return x >= r.left && x < r.right; }) || null;
    const dayOf = (c) => T.parse(c.dataset.day);
    const at = (c, min) => T.addMinutes(dayOf(c), min);

    let mode, ghost = null, moved = false, result = null;
    const x0 = e.clientX, y0 = e.clientY;
    const o = evNode?._occ;
    if (o) {
      if (!canEdit(o.ev)) { showEventPopover(o, evNode); return; }
      mode = e.target.classList.contains("resize") ? "resize" : "move";
    } else mode = "create";
    const anchor = minutesAt(e.clientY);
    const grab = o ? (o.start - dayOf(colNode)) / 60000 - minutesAt(e.clientY) : 0;
    body.setPointerCapture(e.pointerId);
    e.preventDefault();

    const drawGhost = (c, s, en, label) => {
      if (!ghost) { ghost = el("div", { class: "ev ghost", style: `--c:${o ? colorOf(o.ev) : "var(--accent)"}` }); }
      if (ghost.parentNode !== c) c.append(ghost);
      const sm = (s - dayOf(c)) / 60000, em = (en - dayOf(c)) / 60000;
      ghost.style.top = `${sm / 60 * HOUR}px`;
      ghost.style.height = `${Math.max(12, (em - sm) / 60 * HOUR - 2)}px`;
      ghost.replaceChildren(el("b", {}, label), el("span", {}, `${F.time.format(s)} – ${F.time.format(en)}`));
    };

    const move = (ev2) => {
      if (!moved && Math.hypot(ev2.clientX - x0, ev2.clientY - y0) < 5) return;
      moved = true;
      const c = colAt(ev2.clientX) || colNode;
      const m = minutesAt(ev2.clientY);
      if (mode === "create") {
        const a = Math.min(anchor, m), b = Math.max(anchor + SNAP, m);
        result = [at(colNode, a), at(colNode, Math.max(b, a + SNAP))];
        drawGhost(colNode, ...result, "(Geen titel)");
      } else if (mode === "move") {
        evNode.classList.add("dragging");
        const dur = o.end - o.start;
        const s = at(c, Math.round((m + grab) / SNAP) * SNAP);
        result = [s, new Date(s.getTime() + dur)];
        drawGhost(c, ...result, o.ev.title);
      } else {
        const s = o.start;
        const end = at(colNode, Math.max(m, (s - dayOf(colNode)) / 60000 + SNAP));
        result = [s, end];
        drawGhost(colNode, s, end, o.ev.title);
      }
    };
    const up = async () => {
      body.removeEventListener("pointermove", move);
      body.removeEventListener("pointerup", up);
      body.removeEventListener("pointercancel", up);
      if (mode === "create") {
        const [s, en] = moved && result ? result : [at(colNode, anchor), at(colNode, Math.min(1440, anchor + 60))];
        openEditor({ start: s, end: en }).finally(() => ghost?.remove());
        return;
      }
      if (!moved) { showEventPopover(o, evNode); return; }
      ghost?.remove();
      evNode.classList.remove("dragging");
      if (result) await changeTimes(o, result[0], result[1]);
    };
    body.addEventListener("pointermove", move);
    body.addEventListener("pointerup", up);
    body.addEventListener("pointercancel", up);
  }

  // ---------- month ----------
  function renderMonth(main) {
    const start = T.startOfWeek(T.startOfMonth(S.cursor));
    const occs = occurrencesIn(start, T.addDays(start, 42));
    const today = new Date();
    const grid = el("div", { class: "month" },
      ...["ma", "di", "wo", "do", "vr", "za", "zo"].map((d) => el("div", { class: "mdow" }, d)));
    for (let i = 0; i < 42; i++) {
      const d = T.addDays(start, i), next = T.addDays(d, 1);
      const list = occs.filter((o) => o.start < next && (o.end > d || (o.end - o.start === 0 && o.start >= d)));
      const cell = el("div", {
        class: `mcell${d.getMonth() !== S.cursor.getMonth() ? " out" : ""}${T.sameDay(d, today) ? " today" : ""}`,
        onclick: (e) => { if (e.target === cell) openEditor({ start: d, end: next, allDay: true }); },
      }, el("button", { class: "mnum", onclick: () => { S.view = "day"; goto(d); } }, d.getDate() === 1 ? `${d.getDate()} ${F.monthShort.format(d)}` : d.getDate()));
      list.slice(0, list.length > MAX_CHIPS + 1 ? MAX_CHIPS : MAX_CHIPS + 1).forEach((o) => cell.append(chip(o, o.end - o.start >= T.DAY)));
      if (list.length > MAX_CHIPS + 1) cell.append(el("button", { class: "more", onclick: () => { S.view = "day"; goto(d); } }, `+${list.length - MAX_CHIPS} meer`));
      cell.addEventListener("dragover", (e) => { if (S.drag) { e.preventDefault(); cell.classList.add("drop"); } });
      cell.addEventListener("dragleave", () => cell.classList.remove("drop"));
      cell.addEventListener("drop", async (e) => {
        e.preventDefault();
        cell.classList.remove("drop");
        const o = S.drag?.o;
        S.drag = null;
        if (!o) return;
        const days = Math.round((d - T.startOfDay(o.start)) / T.DAY);
        if (days) await changeTimes(o, T.addDays(o.start, days), T.addDays(o.end, days));
      });
      grid.append(cell);
    }
    main.append(grid);
  }

  // ---------- agenda (Planning) ----------
  function renderAgenda(main) {
    const [from, to] = range();
    const occs = occurrencesIn(from, to);
    const box = el("div", { class: "agenda" });
    if (!occs.length) box.append(el("p", { class: "empty" }, S.search ? "Geen afspraken gevonden." : "Geen afspraken in de komende 60 dagen."));
    let lastDay = null;
    for (const o of occs) {
      const day = T.startOfDay(o.start < from ? from : o.start);
      const row = el("div", { class: "arow", style: `--c:${colorOf(o.ev)}`, onclick: (e) => showEventPopover(o, e.currentTarget) },
        el("span", { class: "adate" }, lastDay && T.sameDay(lastDay, day) ? "" : el("span", {}, el("b", {}, day.getDate()), ` ${F.monthShort.format(day)}, ${F.weekday.format(day)}`)),
        el("span", { class: "atime" }, timeLabel(o)),
        el("i", {}),
        el("span", { class: "atitle" }, o.ev.title, o.ev.location && el("small", {}, ` · ${o.ev.location}`)));
      lastDay = day;
      box.append(row);
    }
    main.append(box);
  }

  // ---------- navigation ----------
  function goto(d) {
    S.cursor = T.startOfDay(d);
    S.mini = T.startOfMonth(d);
    hidePopover();
    render();
  }
  function step(dir) {
    const c = S.cursor;
    if (S.view === "day") goto(T.addDays(c, dir));
    else if (S.view === "week") goto(T.addDays(c, 7 * dir));
    else if (S.view === "month") goto(T.addMonths(T.startOfMonth(c), dir));
    else goto(T.addDays(c, 30 * dir));
  }
  $("#today").addEventListener("click", () => goto(new Date()));
  $("#prev").addEventListener("click", () => step(-1));
  $("#next").addEventListener("click", () => step(1));
  $("#view").addEventListener("change", (e) => { S.view = e.target.value; render(); });
  $("#search").addEventListener("input", (e) => {
    S.search = e.target.value;
    if (S.search && S.view !== "agenda") { S.view = "agenda"; }
    render();
  });
  $("#menu").addEventListener("click", () => document.body.classList.toggle("noside"));
  $("#theme").addEventListener("click", () => {
    localStorage.setItem("rmdcal:theme", document.documentElement.dataset.theme === "dark" ? "light" : "dark");
    applyTheme();
  });
  $("#create").addEventListener("click", () => {
    const s = new Date();
    s.setMinutes(Math.ceil(s.getMinutes() / 30) * 30, 0, 0);
    const d = T.sameDay(S.cursor, new Date()) ? s : T.addMinutes(S.cursor, 9 * 60);
    openEditor({ start: d, end: T.addMinutes(d, 60) });
  });

  // ---------- popover ----------
  function showPopover(rect, content) {
    const pop = $("#pop");
    pop.replaceChildren(...content);
    pop.hidden = false;
    const w = pop.offsetWidth, h = pop.offsetHeight;
    let x = rect.right + 8, y = rect.top;
    if (x + w > innerWidth - 8) x = Math.max(8, rect.left - w - 8);
    if (y + h > innerHeight - 8) y = Math.max(8, innerHeight - h - 8);
    pop.style.left = `${x}px`;
    pop.style.top = `${y}px`;
  }
  function hidePopover() { $("#pop").hidden = true; }
  document.addEventListener("pointerdown", (e) => { if (!$("#pop").hidden && !e.target.closest("#pop, .ev, .chip, .arow, #account")) hidePopover(); });

  function showEventPopover(o, node) {
    const ev = o.ev;
    const cal = calById(ev.calendar_id);
    const sameDayEv = T.sameDay(o.start, new Date(o.end.getTime() - 1));
    const when = ev.all_day
      ? (sameDayEv ? F.full.format(o.start) : `${F.dayMonth.format(o.start)} – ${F.dayMonth.format(T.addDays(o.end, -1))}`)
      : `${F.weekdayLong.format(o.start)} ${F.dayMonth.format(o.start)} · ${timeLabel(o)}`;
    const STATUS = { accepted: "✓", declined: "✕", tentative: "?", needsAction: "·" };
    const actions = el("div", { class: "pop-actions" },
      canEdit(ev) && el("button", { class: "icon", title: "Bewerken", "aria-label": "Bewerken", onclick: () => { hidePopover(); openEditor({ occ: o }); } }, "✎"),
      canEdit(ev) && el("button", { class: "icon", title: "Verwijderen", "aria-label": "Verwijderen", onclick: () => { hidePopover(); removeOccurrence(o); } }, "🗑"),
      el("button", { class: "icon", title: "Sluiten", "aria-label": "Sluiten", onclick: hidePopover }, "✕"));
    showPopover(node.getBoundingClientRect(), [
      actions,
      el("h3", { style: `--c:${colorOf(ev)}` }, el("i", {}), ev.title),
      el("p", {}, when),
      ev.rrule && el("p", { class: "muted" }, T.describeRule(ev.rrule, T.parse(ev.start_at))),
      ev.location && el("p", {}, "⌖ ", ev.location),
      ev.description && el("p", { class: "desc" }, ev.description),
      ev.guests?.length && el("div", { class: "guests" }, el("p", { class: "muted" }, `${ev.guests.length} gast${ev.guests.length > 1 ? "en" : ""}`),
        ...ev.guests.map((g) => el("p", {}, `${STATUS[g.status] || "·"} ${g.email}`))),
      ev.reminders?.length && el("p", { class: "muted" }, `⏰ ${ev.reminders.map(reminderLabel).join(", ")}`),
      el("p", { class: "muted" }, "▣ ", cal ? cal.name : "Uitnodiging"),
      myInvite(ev) && el("div", { class: "rsvp" }, el("span", {}, "Gaat u?"), ...rsvpButtons(ev)),
    ]);
  }
  const reminderLabel = (m) => m === 0 ? "bij aanvang" : m % 1440 === 0 ? `${m / 1440} dag van tevoren` : m % 60 === 0 ? `${m / 60} uur van tevoren` : `${m} min van tevoren`;

  // ---------- changes ----------
  const master = (o) => S.events.find((e) => e.id === o.ev.id) || o.ev;

  async function recurringScope(verb) {
    return choose(`Terugkerende afspraak ${verb}`, [["this", "Deze afspraak"], ["all", "Alle afspraken"], ["", "Annuleren"]]);
  }

  async function save(ev) {
    try { return await S.store.saveEvent(ev); } catch (err) { toast(`Opslaan mislukt: ${err.message}`, 6000); throw err; }
  }

  async function changeTimes(o, start, end) {
    const ev = master(o);
    if (ev.rrule) {
      const scope = await recurringScope("wijzigen");
      if (!scope) return render();
      if (scope === "this") {
        await save({ ...ev, exdates: [...(ev.exdates || []), T.ymd(o.start)] });
        await save({ ...ev, id: undefined, ics_uid: null, rrule: null, exdates: [], start_at: start.toISOString(), end_at: end.toISOString() });
      } else {
        const delta = start - o.start;
        const s0 = new Date(T.parse(ev.start_at).getTime() + delta);
        await save({ ...ev, start_at: s0.toISOString(), end_at: new Date(s0.getTime() + (end - start)).toISOString() });
      }
    } else {
      await save({ ...ev, start_at: start.toISOString(), end_at: end.toISOString() });
    }
    await reload();
  }

  async function removeOccurrence(o) {
    const ev = master(o);
    if (ev.rrule) {
      const scope = await recurringScope("verwijderen");
      if (!scope) return;
      if (scope === "this") await save({ ...ev, exdates: [...(ev.exdates || []), T.ymd(o.start)] });
      else await S.store.deleteEvent(ev.id);
    } else {
      await S.store.deleteEvent(ev.id);
    }
    await reload();
    toast(`'${ev.title}' verwijderd`);
  }

  // ---------- editor ----------
  const editor = $("#editor");
  const form = $("#ev-form");

  function repeatOptions(start) {
    const wd = T.WD[start.getDay()];
    return [
      ["", "Wordt niet herhaald"],
      ["DAILY", "Dagelijks"],
      ["WEEKLY", `Wekelijks op ${wd}`],
      ["MONTHLY", `Maandelijks op dag ${start.getDate()}`],
      ["YEARLY", `Jaarlijks op ${F.dayMonth.format(start)}`],
      ["WORKDAYS", "Elke werkdag (maandag t/m vrijdag)"],
      ["CUSTOM", "Aangepast…"],
    ];
  }

  function ruleToOption(r) {
    if (!r) return "";
    const simple = (r.interval || 1) === 1 && !r.until && !r.count;
    if (r.freq === "WEEKLY" && r.byday?.length === 5 && [1, 2, 3, 4, 5].every((d) => r.byday.includes(d)) && simple) return "WORKDAYS";
    if (simple && (r.freq !== "WEEKLY" || (r.byday?.length || 0) <= 1)) return r.freq;
    return "CUSTOM";
  }

  function fillRepeat(start, rule) {
    form.repeat.replaceChildren(...repeatOptions(start).map(([v, l]) => el("option", { value: v }, l)));
    form.repeat.value = ruleToOption(rule);
    const days = rule?.byday?.length ? rule.byday : [start.getDay()];
    $("#byday").replaceChildren(...[1, 2, 3, 4, 5, 6, 0].map((d) =>
      el("label", { class: "dchip", title: T.WD[d] }, el("input", { type: "checkbox", value: d, checked: days.includes(d) }), T.WD[d][0].toUpperCase())));
    form.interval.value = rule?.interval || 1;
    form.freq.value = rule?.freq || "WEEKLY";
    form.until.value = rule?.until || "";
    syncRepeat();
  }
  function syncRepeat() {
    const custom = form.repeat.value === "CUSTOM";
    $("#repeat-custom").hidden = !custom;
    $("#byday").hidden = form.freq.value !== "WEEKLY";
  }
  form.repeat.addEventListener("change", syncRepeat);
  form.freq.addEventListener("change", syncRepeat);
  form.allday.addEventListener("change", () => { form.stime.hidden = form.etime.hidden = form.allday.checked; });
  form.sdate.addEventListener("change", () => {
    // Keep the duration when the start date moves.
    const s = T.parse(form.sdate.value), e = T.parse(form.edate.value);
    if (form._prevStart && !isNaN(s)) form.edate.value = T.ymd(T.addDays(e, Math.round((s - form._prevStart) / T.DAY)));
    form._prevStart = s;
    fillRepeat(s, readRule(s));
  });

  function readRule(start) {
    const v = form.repeat.value;
    if (!v) return null;
    if (v === "WORKDAYS") return { freq: "WEEKLY", interval: 1, byday: [1, 2, 3, 4, 5] };
    if (v !== "CUSTOM") return { freq: v, interval: 1, ...(v === "WEEKLY" ? { byday: [start.getDay()] } : {}) };
    const r = { freq: form.freq.value, interval: Math.max(1, +form.interval.value || 1) };
    if (r.freq === "WEEKLY") {
      r.byday = [...$("#byday").querySelectorAll("input:checked")].map((i) => +i.value);
      if (!r.byday.length) r.byday = [start.getDay()];
    }
    if (form.until.value) r.until = form.until.value;
    return r;
  }

  function openEditor({ occ, start, end, allDay }) {
    if (S.readOnly) return Promise.resolve();
    hidePopover();
    const ev = occ ? master(occ) : null;
    const s = occ ? occ.start : start;
    const e = occ ? occ.end : end;
    const all = occ ? ev.all_day : !!allDay;
    form.reset();
    form.title.value = ev?.title || "";
    form.sdate.value = T.ymd(s);
    form.edate.value = T.ymd(all ? T.addDays(e, -1) : e);
    form.stime.value = T.hm(s);
    form.etime.value = T.hm(e);
    form.allday.checked = all;
    form.stime.hidden = form.etime.hidden = all;
    form._prevStart = T.startOfDay(s);
    form.location.value = ev?.location || "";
    form.description.value = ev?.description || "";
    form.guests.value = (ev?.guests || []).map((g) => g.email).join(", ");
    form.reminder.value = ev ? String(ev.reminders?.[0] ?? "") : (all ? "" : "10");
    form.calendar.replaceChildren(...S.calendars.filter(writable).map((c) => el("option", { value: c.id }, c.name)));
    form.calendar.value = ev?.calendar_id || defaultCal()?.id || "";
    fillRepeat(s, ev?.rrule || null);
    $("#scope").hidden = !ev?.rrule;
    $("#ev-delete").hidden = !ev;
    editor.returnValue = "";
    editor.showModal();
    form.title.focus();
    return new Promise((resolve) => editor.addEventListener("close", async () => {
      try {
        if (editor.returnValue === "save") await saveEditor(occ, ev);
        else if (editor.returnValue === "delete" && occ) await removeOccurrence(occ);
      } catch { /* toast shown */ }
      resolve();
    }, { once: true }));
  }

  async function saveEditor(occ, ev) {
    if (!S.calendars.some(writable)) { toast("Je hebt geen agenda waarin je mag schrijven."); return; }
    const all = form.allday.checked;
    let s, e;
    if (all) {
      s = T.parse(form.sdate.value);
      e = T.addDays(T.parse(form.edate.value), 1);
      if (e <= s) e = T.addDays(s, 1);
    } else {
      s = T.parse(`${form.sdate.value}T${form.stime.value || "09:00"}`);
      e = T.parse(`${form.edate.value}T${form.etime.value || "10:00"}`);
      if (e <= s) e = T.addMinutes(s, 60);
    }
    const data = {
      title: form.title.value.trim() || "(Geen titel)",
      all_day: all,
      location: form.location.value.trim(),
      description: form.description.value.trim(),
      guests: form.guests.value.split(/[,;\s]+/).map((x) => x.trim()).filter((x) => /.+@.+\..+/.test(x))
        .map((email) => (ev?.guests || []).find((g) => g.email === email) || { email, status: "needsAction" }),
      reminders: form.reminder.value === "" ? [] : [+form.reminder.value],
      calendar_id: form.calendar.value,
      rrule: readRule(s),
    };
    if (ev?.rrule && occ) {
      const scope = form.scope.value;
      if (scope === "this") {
        await save({ ...ev, exdates: [...(ev.exdates || []), T.ymd(occ.start)] });
        await save({ ...data, rrule: null, start_at: s.toISOString(), end_at: e.toISOString() });
      } else {
        const s0 = new Date(T.parse(ev.start_at).getTime() + (s - occ.start));
        await save({ ...ev, ...data, start_at: s0.toISOString(), end_at: new Date(s0.getTime() + (e - s)).toISOString() });
      }
    } else {
      await save({ ...(ev || {}), ...data, start_at: s.toISOString(), end_at: e.toISOString() });
    }
    await reload();
    toast(ev ? "Afspraak bijgewerkt" : "Afspraak opgeslagen");
  }

  // ---------- calendars: settings and sharing ----------
  const calDialog = $("#cal-dialog");
  const calForm = $("#cal-form");
  let editingCal = null;

  async function openCalDialog(cal) {
    editingCal = cal;
    $("#cal-dialog-title").textContent = cal ? "Instellingen voor agenda" : "Nieuwe agenda";
    calForm.name.value = cal?.name || "";
    const color = cal?.color || window.CalStore.COLORS[S.calendars.length % window.CalStore.COLORS.length];
    $("#palette").replaceChildren(...window.CalStore.COLORS.map((c) =>
      el("label", { style: `--c:${c}`, title: c }, el("input", { type: "radio", name: "color", value: c, checked: c === color }))));
    $("#cal-delete").hidden = !cal;
    $("#cal-export").hidden = !cal;
    const sharing = S.store.mode === "supabase" && cal;
    $("#share-box").hidden = !cal;
    $("#share-note").textContent = sharing
      ? "De ander maakt een account aan met dit e-mailadres en ziet de agenda dan onder 'Gedeeld met mij'."
      : "Delen werkt zodra Supabase gekoppeld is: iedereen logt dan in met een eigen account.";
    calForm.share_email.disabled = calForm.share_role.disabled = $("#share-add").disabled = !sharing;
    renderPublic(sharing ? cal.public_token : null, !!sharing);
    await renderShares();
    calDialog.returnValue = "";
    calDialog.showModal();
  }

  async function renderShares() {
    const list = $("#share-list");
    list.replaceChildren();
    if (!editingCal || S.store.mode !== "supabase") return;
    const shares = await S.store.listShares(editingCal.id).catch(() => []);
    list.append(...shares.map((s) => el("li", {}, el("span", {}, s.email), el("small", {}, s.role === "editor" ? "Wijzigen" : "Alles zien"),
      el("button", { type: "button", class: "icon small", "aria-label": `Delen met ${s.email} stoppen`, onclick: async () => { await S.store.unshare(editingCal.id, s.email); renderShares(); } }, "✕"))));
  }

  const publicUrl = (token) => `${cfg.PUBLIC_URL ? cfg.PUBLIC_URL.replace(/\/?$/, "/") : location.origin + location.pathname}?public=${token}`;
  function renderPublic(token, enabled) {
    $("#public-on").checked = !!token;
    $("#public-on").disabled = !enabled;
    $("#public-row").hidden = !token;
    $("#public-url").value = token ? publicUrl(token) : "";
  }
  $("#public-on").addEventListener("change", async (e) => {
    try {
      const token = await S.store.setPublic(editingCal.id, e.target.checked);
      editingCal.public_token = token;
      renderPublic(token, true);
    } catch (err) { e.target.checked = !e.target.checked; toast(err.message, 6000); }
  });
  $("#public-copy").addEventListener("click", async () => {
    const url = $("#public-url").value;
    try { await navigator.clipboard.writeText(url); toast("Openbare link gekopieerd"); }
    catch { if (inApp) parentCall("copy", url).then(() => toast("Openbare link gekopieerd")).catch(() => toast(url, 8000)); else toast(url, 8000); }
  });

  $("#share-add").addEventListener("click", async () => {
    const email = calForm.share_email.value.trim();
    if (!email) return;
    try {
      await S.store.share(editingCal.id, email, calForm.share_role.value);
      calForm.share_email.value = "";
      renderShares();
    } catch (err) { toast(err.message, 6000); }
  });
  $("#cal-export").addEventListener("click", () => exportCalendars([editingCal]));
  $("#add-cal").addEventListener("click", () => openCalDialog(null));

  calDialog.addEventListener("close", async () => {
    const v = calDialog.returnValue;
    try {
      if (v === "save") {
        await S.store.saveCalendar({ id: editingCal?.id, name: calForm.name.value.trim(), color: calForm.color.value });
      } else if (v === "delete" && editingCal) {
        const sure = await choose(`'${editingCal.name}' en alle afspraken erin verwijderen?`, [["yes", "Verwijderen", "danger"], ["", "Annuleren"]]);
        if (sure) await S.store.deleteCalendar(editingCal.id);
      }
    } catch (err) { toast(err.message, 6000); }
    await reload();
  });

  // ---------- import / export / web link ----------
  async function saveFile(name, text) {
    if (inApp) {
      const path = await parentCall("save", { name, content: text });
      toast(`Opgeslagen in ${path}`, 6000);
      return;
    }
    const a = el("a", { href: URL.createObjectURL(new Blob([text], { type: "text/calendar" })), download: name });
    document.body.append(a);
    a.click();
    a.remove();
  }

  async function exportCalendars(cals) {
    const ids = new Set(cals.map((c) => c.id));
    const evs = S.events.filter((e) => ids.has(e.calendar_id));
    const name = cals.length === 1 ? cals[0].name : "agenda";
    try { await saveFile(`${name.replace(/[^\w\- ]+/g, "").trim() || "agenda"}.ics`, window.CalIcs.exportIcs(name, evs)); }
    catch (err) { toast(err.message, 6000); }
  }
  $("#export").addEventListener("click", () => exportCalendars(S.calendars.filter((c) => c.role === "owner" && !S.hidden.has(c.id))));

  $("#import").addEventListener("click", () => $("#import-file").click());
  $("#import-file").addEventListener("change", async (e) => {
    const files = [...e.target.files];
    e.target.value = "";
    let total = 0;
    for (const file of files) {
      const { name, events } = window.CalIcs.importIcs(await file.text());
      if (!events.length) continue;
      const cal = await S.store.saveCalendar({ name: name || file.name.replace(/\.ics$/i, "") });
      const known = new Set(S.events.map((x) => x.ics_uid).filter(Boolean));
      for (const ev of events) {
        if (ev.ics_uid && known.has(ev.ics_uid)) continue;
        await S.store.saveEvent({ ...ev, calendar_id: cal.id });
        total++;
      }
    }
    await reload();
    toast(total ? `${total} afspraken geïmporteerd` : "Geen nieuwe afspraken gevonden in dit bestand");
  });

  $("#weblink").addEventListener("click", async () => {
    const url = cfg.PUBLIC_URL;
    if (!url) {
      toast("Er is nog geen web-versie. Zet na het deployen naar Vercel de URL in PUBLIC_URL (calendar/config.js).", 7000);
      return;
    }
    try { await navigator.clipboard.writeText(url); toast(`Link gekopieerd: ${url}`); }
    catch { if (inApp) parentCall("copy", url).then(() => toast(`Link gekopieerd: ${url}`)).catch(() => toast(url, 8000)); else toast(url, 8000); }
  });

  // ---------- AI ----------
  let undo = null;
  const aiForm = $("#ai");

  function aiContext(request) {
    const now = new Date();
    const from = T.addDays(T.startOfDay(now), -14), to = T.addDays(now, 120);
    const events = S.events
      .filter((ev) => canEdit(ev) && (ev.rrule || T.occurrences(ev, from, to).length))
      .slice(0, 400)
      .map((ev) => ({
        id: ev.id, title: ev.title, calendar_id: ev.calendar_id, all_day: ev.all_day,
        start_at: ev.all_day ? T.ymd(T.parse(ev.start_at)) : T.localIso(T.parse(ev.start_at)),
        end_at: ev.all_day ? T.ymd(T.parse(ev.end_at)) : T.localIso(T.parse(ev.end_at)),
        location: ev.location || undefined, rrule: ev.rrule || undefined,
      }));
    return {
      request,
      now: `${T.localIso(now)} (${F.weekdayLong.format(now)})`,
      timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
      default_calendar_id: defaultCal()?.id,
      calendars: S.calendars.filter(writable).map((c) => ({ id: c.id, name: c.name })),
      events,
    };
  }

  async function callAi(payload) {
    if (inApp) return parentCall("ai", payload);
    if (S.store.mode === "supabase") {
      const backend = $("#ai-backend").value;
      if (backend) return S.store.askLocalAi(backend, payload);
    }
    const endpoint = cfg.AI_ENDPOINT;
    if (!endpoint || S.store.mode !== "supabase") throw new Error("de lokale AI staat uit. Start de AI-worker op je computer (zie worker/README.md).");
    const res = await fetch(endpoint, {
      method: "POST",
      headers: { "Content-Type": "application/json", apikey: cfg.SUPABASE_ANON_KEY, Authorization: `Bearer ${await S.store.token()}` },
      body: JSON.stringify(payload),
    });
    if (!res.ok) throw new Error(`AI: ${res.status} ${await res.text()}`);
    return res.json();
  }

  const toIso = (v, allDay) => (allDay ? T.parse(String(v).slice(0, 10)) : T.parse(v)).toISOString();

  async function applyActions(actions) {
    const steps = [];
    const writableIds = new Set(S.calendars.filter(writable).map((c) => c.id));
    for (const a of actions || []) {
      if (a.op === "create" && a.event) {
        const x = a.event;
        const all = !!x.all_day;
        const start = toIso(x.start_at, all);
        let end = x.end_at ? toIso(x.end_at, all) : null;
        if (!end || end <= start) end = (all ? T.addDays(T.parse(start), 1) : T.addMinutes(T.parse(start), 60)).toISOString();
        const saved = await save({
          title: x.title, all_day: all, start_at: start, end_at: end, location: x.location, description: x.description,
          rrule: x.rrule || null, reminders: x.reminders ?? (all ? [] : [10]),
          guests: (x.guests || []).map((email) => ({ email, status: "needsAction" })),
          calendar_id: writableIds.has(x.calendar_id) ? x.calendar_id : defaultCal()?.id,
        });
        steps.push({ created: saved.id });
      } else if (a.op === "update" && a.id) {
        const prev = S.events.find((e) => e.id === a.id);
        if (!prev || !canEdit(prev)) continue;
        const c = { ...(a.changes || {}) };
        const all = c.all_day ?? prev.all_day;
        if (c.start_at) c.start_at = toIso(c.start_at, all);
        if (c.end_at) c.end_at = toIso(c.end_at, all);
        if (c.start_at && !c.end_at) c.end_at = new Date(T.parse(c.start_at).getTime() + (T.parse(prev.end_at) - T.parse(prev.start_at))).toISOString();
        if (c.calendar_id && !writableIds.has(c.calendar_id)) delete c.calendar_id;
        if (c.guests) c.guests = c.guests.map((g) => typeof g === "string" ? { email: g, status: "needsAction" } : g);
        await save({ ...prev, ...c });
        steps.push({ updated: prev });
      } else if (a.op === "delete" && a.id) {
        const prev = S.events.find((e) => e.id === a.id);
        if (!prev || !canEdit(prev)) continue;
        await S.store.deleteEvent(prev.id);
        steps.push({ deleted: prev });
      }
    }
    return steps;
  }

  // Which local AIs the worker on my computer offers; refreshed every 30 seconds.
  async function refreshAiBackends() {
    const sel = $("#ai-backend");
    if (inApp || S.store?.mode !== "supabase") { sel.hidden = true; return; }
    const list = await S.store.aiBackends().catch(() => []);
    const want = sel.value || localStorage.getItem("rmdcal:ai-backend");
    const label = (b) => b === "claude" ? "Claude (lokaal)" : b === "codex" ? "Codex (lokaal)" : b.startsWith("ollama:") ? `Ollama ${b.slice(7)}` : b;
    sel.replaceChildren(...(list.length ? list.map((b) => el("option", { value: b }, label(b))) : [el("option", { value: "" }, "Lokale AI uit")]));
    if (list.includes(want)) sel.value = want;
    sel.hidden = false;
    sel.title = list.length ? "Welke AI op je computer antwoordt" : "Start de AI-worker op je computer om de AI te gebruiken";
  }
  $("#ai-backend").addEventListener("change", (e) => localStorage.setItem("rmdcal:ai-backend", e.target.value));

  aiForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const input = $("#ai-input");
    const text = input.value.trim();
    if (!text) return;
    const reply = $("#ai-reply");
    reply.hidden = false;
    $("#ai-undo").hidden = true;
    reply.firstElementChild.textContent = "Even denken…";
    aiForm.classList.add("busy");
    $("#ai-send").disabled = true;
    try {
      const res = await callAi(aiContext(text));
      const steps = await applyActions(res.actions);
      undo = steps.length ? steps : null;
      $("#ai-undo").hidden = !undo;
      reply.firstElementChild.textContent = res.reply || (steps.length ? "Klaar." : "Ik heb niets gewijzigd.");
      input.value = "";
      await reload();
      // Jump to the first new or moved event so the user sees what changed.
      const first = res.actions?.find((a) => a.op === "create")?.event?.start_at || res.actions?.find((a) => a.op === "update")?.changes?.start_at;
      if (first) goto(T.parse(String(first).slice(0, 10)));
    } catch (err) {
      reply.firstElementChild.textContent = `AI-fout: ${err.message}`;
    } finally {
      aiForm.classList.remove("busy");
      $("#ai-send").disabled = false;
    }
  });
  $("#ai-undo").addEventListener("click", async () => {
    if (!undo) return;
    for (const s of [...undo].reverse()) {
      if (s.created) await S.store.deleteEvent(s.created);
      if (s.updated) await S.store.saveEvent(s.updated);
      if (s.deleted) await S.store.saveEvent(s.deleted);
    }
    undo = null;
    $("#ai-undo").hidden = true;
    $("#ai-reply").firstElementChild.textContent = "Ongedaan gemaakt.";
    await reload();
  });
  $("#ai-close").addEventListener("click", () => { $("#ai-reply").hidden = true; });

  // ---------- reminders ----------
  function notify(title, body) {
    if (inApp) return parentCall("notify", { title, body }).catch(() => {});
    if ("Notification" in window && Notification.permission === "granted") new Notification(title, { body });
    else toast(`${title} · ${body}`, 10000);
  }
  function startReminders() {
    if (!inApp && "Notification" in window && Notification.permission === "default") {
      document.addEventListener("click", () => Notification.requestPermission(), { once: true });
    }
    const fired = new Set(JSON.parse(localStorage.getItem("rmdcal:fired") || "[]"));
    const tick = () => {
      const now = new Date();
      for (const o of occurrencesIn(T.addMinutes(now, -2), T.addDays(now, 2))) {
        for (const m of o.ev.reminders || []) {
          const at = T.addMinutes(o.start, -m);
          const key = `${o.key}:${m}`;
          if (at <= now && now - at < 5 * 60000 && !fired.has(key)) {
            fired.add(key);
            notify(o.ev.title, `${timeLabel(o)}${o.ev.location ? ` · ${o.ev.location}` : ""}`);
          }
        }
      }
      localStorage.setItem("rmdcal:fired", JSON.stringify([...fired].slice(-500)));
      // Move the red now-line.
      const line = $(".col.today .now");
      if (line) line.style.top = `${(now.getHours() * 60 + now.getMinutes()) / 60 * HOUR}px`;
    };
    tick();
    setInterval(tick, 30000);
  }

  // ---------- keyboard (Google Calendar keys) ----------
  const NAV = { Digit1: "terminal", Digit2: "agents", Digit3: "kalender", Digit4: "skills", Digit5: "logboek", KeyK: "skills" };
  document.addEventListener("keydown", (e) => {
    if (inApp && e.ctrlKey && e.shiftKey && NAV[e.code]) {
      e.preventDefault();
      window.parent.postMessage({ orchNav: NAV[e.code] }, "*");
      return;
    }
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    if (e.target.closest("input, textarea, select, dialog") || $("#cal").hidden) {
      if (e.key === "Escape" && e.target.id === "search") { e.target.value = ""; S.search = ""; render(); e.target.blur(); }
      return;
    }
    const k = e.key.toLowerCase();
    const act = {
      t: () => goto(new Date()), j: () => step(1), n: () => step(1), k: () => step(-1), p: () => step(-1),
      d: () => { S.view = "day"; render(); }, w: () => { S.view = "week"; render(); },
      m: () => { S.view = "month"; render(); }, a: () => { S.view = "agenda"; render(); },
      c: () => $("#create").click(), "/": () => $("#search").focus(), escape: hidePopover,
      ".": () => $("#ai-input").focus(),
    }[k];
    if (act) { e.preventDefault(); act(); }
  });

  boot();
})();
