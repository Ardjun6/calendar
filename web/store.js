// Data layer. Two stores with the same async interface:
//   LocalStore    – one user, everything in localStorage (default, no setup)
//   SupabaseStore – accounts, shared calendars and invitations (needs config.js)
//
// Calendar: { id, name, color, role: "owner"|"editor"|"viewer", owner_email }
// Event:    { id, calendar_id, title, start_at, end_at (ISO), all_day, location,
//             description, rrule: null|{freq, interval, byday[], until, count},
//             exdates: ["YYYY-MM-DD"], reminders: [minutes], guests: [{email, status}],
//             ics_uid }
(() => {
  const uid = () => (crypto.randomUUID ? crypto.randomUUID() : `${Date.now().toString(36)}${Math.random().toString(36).slice(2)}`);
  const COLORS = ["#1a73e8", "#0b8043", "#d50000", "#f4511e", "#f6bf26", "#8e24aa", "#039be5", "#616161", "#e67c73", "#33b679"];

  function normEvent(e) {
    return {
      id: e.id || uid(),
      calendar_id: e.calendar_id,
      title: e.title || "(Geen titel)",
      start_at: e.start_at,
      end_at: e.end_at,
      all_day: !!e.all_day,
      location: e.location || "",
      description: e.description || "",
      rrule: e.rrule || null,
      exdates: e.exdates || [],
      reminders: e.reminders ?? [10],
      guests: e.guests || [],
      ics_uid: e.ics_uid || null,
    };
  }

  class LocalStore {
    constructor() {
      this.mode = "local";
      this.key = "rmdcal:v1";
      this.listeners = [];
    }
    load() {
      try { return JSON.parse(localStorage.getItem(this.key)) || null; } catch { return null; }
    }
    save() {
      localStorage.setItem(this.key, JSON.stringify(this.db));
      this.listeners.forEach((f) => f());
    }
    async init() {
      this.db = this.load() || { calendars: [{ id: uid(), name: "Mijn agenda", color: COLORS[0], role: "owner" }], events: [] };
      this.save();
      // Another tab or window changed the data.
      window.addEventListener("storage", (e) => { if (e.key === this.key) { this.db = this.load(); this.listeners.forEach((f) => f()); } });
      return { user: { id: "local", email: "lokaal" } };
    }
    onChange(f) { this.listeners.push(f); }
    async listCalendars() { return this.db.calendars.map((c) => ({ ...c, role: "owner" })); }
    async saveCalendar(c) {
      const cal = { id: c.id || uid(), name: c.name || "Agenda", color: c.color || COLORS[this.db.calendars.length % COLORS.length], role: "owner" };
      const i = this.db.calendars.findIndex((x) => x.id === cal.id);
      if (i >= 0) this.db.calendars[i] = cal; else this.db.calendars.push(cal);
      this.save();
      return cal;
    }
    async deleteCalendar(id) {
      this.db.calendars = this.db.calendars.filter((c) => c.id !== id);
      this.db.events = this.db.events.filter((e) => e.calendar_id !== id);
      this.save();
    }
    async listEvents() { return this.db.events.map((e) => ({ ...e })); }
    async saveEvent(e) {
      const ev = normEvent(e);
      const i = this.db.events.findIndex((x) => x.id === ev.id);
      if (i >= 0) this.db.events[i] = ev; else this.db.events.push(ev);
      this.save();
      return ev;
    }
    async deleteEvent(id) {
      this.db.events = this.db.events.filter((e) => e.id !== id);
      this.save();
    }
    // Accounts, sharing and invitations need Supabase.
    async listShares() { return []; }
    async share() { throw new Error("Delen werkt zodra Supabase gekoppeld is."); }
    async unshare() {}
    async respond() {}
    async signOut() {}
  }

  class SupabaseStore {
    constructor(cfg) {
      this.mode = "supabase";
      this.sb = window.supabase.createClient(cfg.SUPABASE_URL, cfg.SUPABASE_ANON_KEY);
      this.listeners = [];
    }
    check({ data, error }) {
      if (error) throw new Error(error.message);
      return data;
    }
    async init() {
      const { data } = await this.sb.auth.getSession();
      this.session = data.session;
      this.user = data.session?.user || null;
      if (this.user) this.subscribe();
      return { user: this.user };
    }
    async signIn(email, password) {
      this.check(await this.sb.auth.signInWithPassword({ email, password }));
      return this.init();
    }
    async signUp(email, password) {
      const data = this.check(await this.sb.auth.signUp({ email, password, options: { emailRedirectTo: location.origin + location.pathname } }));
      if (!data.session) return { user: null, confirm: true };
      return this.init();
    }
    async signOut() { await this.sb.auth.signOut(); }
    async token() { return (await this.sb.auth.getSession()).data.session?.access_token; }
    subscribe() {
      const ping = () => this.listeners.forEach((f) => f());
      this.sb.channel("cal").on("postgres_changes", { event: "*", schema: "public" }, ping).subscribe();
    }
    onChange(f) { this.listeners.push(f); }

    async listCalendars() {
      const own = this.check(await this.sb.from("calendars").select("*").eq("owner", this.user.id));
      const shared = this.check(await this.sb.from("calendar_members").select("role, calendars(*, profiles!calendars_owner_fkey(email))").eq("user_id", this.user.id));
      return [
        ...own.map((c) => ({ ...c, role: "owner" })),
        ...shared.filter((m) => m.calendars).map((m) => ({ ...m.calendars, role: m.role, owner_email: m.calendars.profiles?.email })),
      ];
    }
    async saveCalendar(c) {
      const row = { name: c.name, color: c.color || COLORS[0] };
      if (c.id) return this.check(await this.sb.from("calendars").update(row).eq("id", c.id).select().single());
      return this.check(await this.sb.from("calendars").insert({ ...row, owner: this.user.id }).select().single());
    }
    async deleteCalendar(id) { this.check(await this.sb.from("calendars").delete().eq("id", id)); }

    async listEvents() {
      // RLS returns events of calendars I own or that are shared with me,
      // plus events I am invited to.
      const rows = this.check(await this.sb.from("events").select("*, event_guests(email, status)"));
      return rows.map((r) => ({ ...r, guests: r.event_guests || [], event_guests: undefined }));
    }
    async saveEvent(e) {
      const ev = normEvent(e);
      const { guests, ...row } = ev;
      const saved = this.check(await this.sb.from("events").upsert(row).select().single());
      const old = this.check(await this.sb.from("event_guests").select("email").eq("event_id", saved.id)).map((g) => g.email);
      const want = guests.map((g) => g.email.toLowerCase());
      const gone = old.filter((m) => !want.includes(m));
      if (gone.length) this.check(await this.sb.from("event_guests").delete().eq("event_id", saved.id).in("email", gone));
      const added = want.filter((m) => !old.includes(m)).map((email) => ({ event_id: saved.id, email }));
      if (added.length) this.check(await this.sb.from("event_guests").insert(added));
      return { ...saved, guests };
    }
    async deleteEvent(id) { this.check(await this.sb.from("events").delete().eq("id", id)); }

    async listShares(calendarId) {
      return this.check(await this.sb.from("calendar_members").select("role, profiles!calendar_members_user_id_fkey(email)").eq("calendar_id", calendarId))
        .map((m) => ({ email: m.profiles?.email, role: m.role }));
    }
    async share(calendarId, email, role) {
      this.check(await this.sb.rpc("share_calendar", { cal: calendarId, member_email: email.toLowerCase(), member_role: role }));
    }
    async unshare(calendarId, email) {
      this.check(await this.sb.rpc("unshare_calendar", { cal: calendarId, member_email: email.toLowerCase() }));
    }
    // Local AI: backends of a worker on my own computer that checked in during the last minute.
    async aiBackends() {
      const since = new Date(Date.now() - 60000).toISOString();
      const rows = this.check(await this.sb.from("ai_workers").select("backends").eq("user_id", this.user.id).gte("seen_at", since));
      return rows[0]?.backends || [];
    }
    // Queue a question for the local AI worker and wait for its answer.
    async askLocalAi(backend, payload) {
      const row = this.check(await this.sb.from("ai_requests").insert({ backend, payload }).select("id").single());
      const started = Date.now();
      for (;;) {
        await new Promise((r) => setTimeout(r, 1000));
        const r = this.check(await this.sb.from("ai_requests").select("status, result, error").eq("id", row.id).single());
        if (r.status === "done") { this.sb.from("ai_requests").delete().eq("id", row.id).then(() => {}); return r.result; }
        if (r.status === "error") { this.sb.from("ai_requests").delete().eq("id", row.id).then(() => {}); throw new Error(r.error); }
        const waited = Date.now() - started;
        if ((r.status === "pending" && waited > 20000) || waited > 200000) {
          await this.sb.from("ai_requests").delete().eq("id", row.id);
          throw new Error(r.status === "pending" ? "je computer met de lokale AI reageert niet. Staat hij aan?" : "de lokale AI deed er te lang over.");
        }
      }
    }

    // Public read-only link: returns the token, or null when switched off.
    async setPublic(calendarId, enabled) {
      return this.check(await this.sb.rpc("set_calendar_public", { cal: calendarId, enabled }));
    }
    async respond(eventId, status) {
      this.check(await this.sb.from("event_guests").update({ status }).eq("event_id", eventId).eq("email", this.user.email.toLowerCase()));
    }
  }

  // Read-only view of one calendar through its public link (?public=<token>), no login.
  class PublicStore {
    constructor(cfg, token) {
      this.mode = "public";
      this.token = token;
      this.sb = window.supabase.createClient(cfg.SUPABASE_URL, cfg.SUPABASE_ANON_KEY, { auth: { persistSession: false } });
      this.listeners = [];
    }
    async fetch() {
      const { data, error } = await this.sb.rpc("public_calendar", { token: this.token });
      if (error) throw new Error(error.message);
      if (!data) throw new Error("Deze link werkt niet meer. Vraag de eigenaar om een nieuwe.");
      this.data = data;
    }
    async init() {
      await this.fetch();
      // Anonymous visitors get no realtime events, so check for changes every minute.
      setInterval(() => this.fetch().then(() => this.listeners.forEach((f) => f())).catch(() => {}), 60000);
      return { user: { id: "public", email: "" } };
    }
    onChange(f) { this.listeners.push(f); }
    async listCalendars() {
      const { events, ...cal } = this.data;
      return [{ ...cal, role: "viewer" }];
    }
    async listEvents() { return this.data.events.map((e) => ({ ...e, guests: [], reminders: [] })); }
    async listShares() { return []; }
    async signOut() {}
  }

  window.CalStore = {
    COLORS,
    uid,
    create() {
      const cfg = window.CAL_CONFIG || {};
      const token = new URLSearchParams(location.search).get("public");
      if (token && cfg.SUPABASE_URL && window.supabase) return new PublicStore(cfg, token);
      if (cfg.SUPABASE_URL && cfg.SUPABASE_ANON_KEY && window.supabase) return new SupabaseStore(cfg);
      return new LocalStore();
    },
  };
})();
