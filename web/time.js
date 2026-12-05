// Date helpers and recurrence expansion. Weeks start on Monday (nl-NL).
(() => {
  const DAY = 86400000;
  const pad = (n) => String(n).padStart(2, "0");
  const startOfDay = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate());
  const addDays = (d, n) => new Date(d.getFullYear(), d.getMonth(), d.getDate() + n, d.getHours(), d.getMinutes(), d.getSeconds());
  const addMonths = (d, n) => new Date(d.getFullYear(), d.getMonth() + n, d.getDate(), d.getHours(), d.getMinutes());
  const addMinutes = (d, n) => new Date(d.getTime() + n * 60000);
  const startOfWeek = (d) => { const s = startOfDay(d); return addDays(s, -((s.getDay() + 6) % 7)); };
  const startOfMonth = (d) => new Date(d.getFullYear(), d.getMonth(), 1);
  const sameDay = (a, b) => a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth() && a.getDate() === b.getDate();
  const ymd = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
  const hm = (d) => `${pad(d.getHours())}:${pad(d.getMinutes())}`;
  // Local ISO without offset, as the AI and the date inputs use it.
  const localIso = (d) => `${ymd(d)}T${hm(d)}:00`;

  // "YYYY-MM-DD" is local midnight (Date would read it as UTC); anything else goes to Date.
  function parse(s) {
    if (s instanceof Date) return new Date(s);
    const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(s || "");
    if (m) return new Date(+m[1], +m[2] - 1, +m[3]);
    return new Date(s);
  }

  const fmt = (opts) => new Intl.DateTimeFormat("nl-NL", opts);
  const F = {
    time: fmt({ hour: "2-digit", minute: "2-digit" }),
    weekday: fmt({ weekday: "short" }),
    weekdayLong: fmt({ weekday: "long" }),
    dayMonth: fmt({ day: "numeric", month: "long" }),
    monthYear: fmt({ month: "long", year: "numeric" }),
    full: fmt({ weekday: "long", day: "numeric", month: "long", year: "numeric" }),
    monthShort: fmt({ month: "short" }),
  };

  // Occurrences of an event that overlap [from, to): [{ ev, start, end, key }].
  function occurrences(ev, from, to) {
    const s0 = parse(ev.start_at);
    const e0 = parse(ev.end_at);
    const dur = Math.max(0, e0 - s0);
    const out = [];
    const push = (s) => {
      const e = new Date(s.getTime() + dur);
      if (s < to && (e > from || (dur === 0 && s >= from))) out.push({ ev, start: s, end: e, key: `${ev.id}@${ymd(s)}` });
    };
    const r = ev.rrule;
    if (!r) { push(s0); return out; }

    const interval = Math.max(1, r.interval || 1);
    const until = r.until ? addDays(parse(r.until), 1) : null; // inclusive day
    const ex = new Set(ev.exdates || []);
    let n = 0;
    const take = (s) => {
      if (s < s0) return true;
      if (until && s >= until) return false;
      if (r.count && n >= r.count) return false;
      n++;
      if (!ex.has(ymd(s))) push(s);
      return s < to;
    };

    for (let i = 0; i < 20000; i++) {
      if (r.freq === "WEEKLY") {
        const days = r.byday?.length ? [...r.byday].sort((a, b) => ((a + 6) % 7) - ((b + 6) % 7)) : [s0.getDay()];
        const week = addDays(startOfWeek(s0), i * 7 * interval);
        for (const wd of days) {
          const day = addDays(week, (wd + 6) % 7);
          const s = new Date(day.getFullYear(), day.getMonth(), day.getDate(), s0.getHours(), s0.getMinutes());
          if (!take(s)) return out;
        }
        continue;
      }
      let s;
      if (r.freq === "DAILY") s = addDays(s0, i * interval);
      else if (r.freq === "MONTHLY") { s = addMonths(s0, i * interval); if (s.getDate() !== s0.getDate()) continue; }
      else if (r.freq === "YEARLY") { s = addMonths(s0, i * 12 * interval); if (s.getDate() !== s0.getDate()) continue; }
      else { push(s0); return out; }
      if (!take(s)) return out;
    }
    return out;
  }

  const WD = ["zondag", "maandag", "dinsdag", "woensdag", "donderdag", "vrijdag", "zaterdag"];
  function describeRule(r, start) {
    if (!r) return "";
    const every = (r.interval || 1) > 1 ? `Elke ${r.interval} ` : "Elke ";
    let t;
    if (r.freq === "DAILY") t = (r.interval || 1) > 1 ? `${every}dagen` : "Dagelijks";
    else if (r.freq === "WEEKLY") {
      const days = (r.byday?.length ? r.byday : [start.getDay()]);
      t = days.length === 5 && [1, 2, 3, 4, 5].every((d) => days.includes(d)) ? "Elke werkdag" : `${(r.interval || 1) > 1 ? `${every}weken` : "Wekelijks"} op ${days.map((d) => WD[d]).join(", ")}`;
    } else if (r.freq === "MONTHLY") t = `${(r.interval || 1) > 1 ? `${every}maanden` : "Maandelijks"} op dag ${start.getDate()}`;
    else if (r.freq === "YEARLY") t = `Jaarlijks op ${F.dayMonth.format(start)}`;
    if (r.until) t += `, tot ${F.dayMonth.format(parse(r.until))}`;
    if (r.count) t += `, ${r.count} keer`;
    return t;
  }

  window.CalTime = { DAY, pad, startOfDay, addDays, addMonths, addMinutes, startOfWeek, startOfMonth, sameDay, ymd, hm, localIso, parse, F, occurrences, describeRule, WD };
})();
