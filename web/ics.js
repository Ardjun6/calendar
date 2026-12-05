// iCalendar (.ics) import and export, for Google Calendar and other apps.
// Google: Instellingen > Importeren en exporteren > Exporteren gives a zip with one .ics per agenda.
(() => {
  const T = window.CalTime;
  const BYDAY = ["SU", "MO", "TU", "WE", "TH", "FR", "SA"];

  const esc = (s) => String(s || "").replace(/\\/g, "\\\\").replace(/\n/g, "\\n").replace(/,/g, "\\,").replace(/;/g, "\\;");
  const unesc = (s) => s.replace(/\\n/gi, "\n").replace(/\\([,;\\])/g, "$1");
  const utc = (d) => d.toISOString().replace(/[-:]/g, "").replace(/\.\d{3}/, "");
  const dateOnly = (d) => T.ymd(d).replace(/-/g, "");
  // Lines longer than 75 octets are folded (RFC 5545).
  const fold = (line) => line.length <= 74 ? line : line.match(/.{1,73}/g).join("\r\n ");

  function exportIcs(calendarName, events) {
    const out = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//RMD-orch//Agenda//NL", "CALSCALE:GREGORIAN", `X-WR-CALNAME:${esc(calendarName)}`];
    for (const ev of events) {
      const s = T.parse(ev.start_at), e = T.parse(ev.end_at);
      out.push("BEGIN:VEVENT", `UID:${ev.ics_uid || `${ev.id}@rmd-orch`}`, `DTSTAMP:${utc(new Date())}`);
      if (ev.all_day) out.push(`DTSTART;VALUE=DATE:${dateOnly(s)}`, `DTEND;VALUE=DATE:${dateOnly(e)}`);
      else out.push(`DTSTART:${utc(s)}`, `DTEND:${utc(e)}`);
      out.push(`SUMMARY:${esc(ev.title)}`);
      if (ev.location) out.push(`LOCATION:${esc(ev.location)}`);
      if (ev.description) out.push(`DESCRIPTION:${esc(ev.description)}`);
      if (ev.rrule) {
        const r = ev.rrule;
        const parts = [`FREQ=${r.freq}`];
        if ((r.interval || 1) > 1) parts.push(`INTERVAL=${r.interval}`);
        if (r.byday?.length) parts.push(`BYDAY=${r.byday.map((d) => BYDAY[d]).join(",")}`);
        if (r.count) parts.push(`COUNT=${r.count}`);
        if (r.until) parts.push(`UNTIL=${r.until.replace(/-/g, "")}T235959Z`);
        out.push(`RRULE:${parts.join(";")}`);
      }
      for (const x of ev.exdates || []) {
        if (ev.all_day) out.push(`EXDATE;VALUE=DATE:${x.replace(/-/g, "")}`);
        else { const d = T.parse(x); d.setHours(s.getHours(), s.getMinutes()); out.push(`EXDATE:${utc(d)}`); }
      }
      for (const g of ev.guests || []) out.push(`ATTENDEE;PARTSTAT=${(g.status || "needsAction").toUpperCase()}:mailto:${g.email}`);
      for (const m of ev.reminders || []) out.push("BEGIN:VALARM", "ACTION:DISPLAY", `DESCRIPTION:${esc(ev.title)}`, `TRIGGER:-PT${m}M`, "END:VALARM");
      out.push("END:VEVENT");
    }
    out.push("END:VCALENDAR");
    return out.map(fold).join("\r\n") + "\r\n";
  }

  // "20261205T140000Z" → UTC; "20261205T140000" (with or without TZID) → local; "20261205" → all-day.
  function icsDate(value) {
    const m = /^(\d{4})(\d{2})(\d{2})(?:T(\d{2})(\d{2})(\d{2})(Z)?)?$/.exec(value.trim());
    if (!m) return null;
    const [, y, mo, d, h, mi, s, z] = m;
    if (h === undefined) return { date: new Date(+y, +mo - 1, +d), allDay: true };
    if (z) return { date: new Date(Date.UTC(+y, +mo - 1, +d, +h, +mi, +s)), allDay: false };
    return { date: new Date(+y, +mo - 1, +d, +h, +mi, +s), allDay: false };
  }

  function durationMs(v) {
    const m = /^-?P(?:(\d+)W)?(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?$/.exec(v || "");
    if (!m) return null;
    const [, w, d, h, mi, s] = m.map((x) => +x || 0);
    return ((((w * 7 + d) * 24 + h) * 60 + mi) * 60 + s) * 1000;
  }

  function importIcs(text) {
    const lines = text.replace(/\r?\n[ \t]/g, "").split(/\r?\n/);
    const events = [];
    let cur = null, inAlarm = false, name = "";
    for (const line of lines) {
      const i = line.indexOf(":");
      if (i < 0) continue;
      const [key, ...params] = line.slice(0, i).split(";");
      const value = line.slice(i + 1);
      const K = key.toUpperCase();
      if (K === "X-WR-CALNAME" && !cur) name = unesc(value);
      if (K === "BEGIN" && value === "VEVENT") { cur = { exdates: [], guests: [], reminders: [] }; continue; }
      if (K === "BEGIN" && value === "VALARM") { inAlarm = true; continue; }
      if (K === "END" && value === "VALARM") { inAlarm = false; continue; }
      if (!cur) continue;
      if (K === "END" && value === "VEVENT") {
        if (cur.start) {
          const start = cur.start.date;
          let end = cur.end?.date || (cur.dur != null ? new Date(start.getTime() + cur.dur) : null);
          if (!end) end = cur.start.allDay ? T.addDays(start, 1) : T.addMinutes(start, 60);
          events.push({
            title: cur.title || "(Geen titel)", location: cur.location || "", description: cur.description || "",
            all_day: cur.start.allDay, start_at: start.toISOString(), end_at: end.toISOString(),
            rrule: cur.rrule || null, exdates: cur.exdates, guests: cur.guests,
            reminders: cur.reminders.length ? cur.reminders : [], ics_uid: cur.uid || null,
          });
        }
        cur = null;
        continue;
      }
      if (inAlarm) {
        if (K === "TRIGGER") { const ms = durationMs(value); if (ms != null) cur.reminders.push(Math.round(ms / 60000)); }
        continue;
      }
      if (K === "SUMMARY") cur.title = unesc(value);
      else if (K === "LOCATION") cur.location = unesc(value);
      else if (K === "DESCRIPTION") cur.description = unesc(value);
      else if (K === "UID") cur.uid = value;
      else if (K === "DTSTART") cur.start = icsDate(value);
      else if (K === "DTEND") cur.end = icsDate(value);
      else if (K === "DURATION") cur.dur = durationMs(value);
      else if (K === "EXDATE") value.split(",").forEach((v) => { const d = icsDate(v); if (d) cur.exdates.push(T.ymd(d.date)); });
      else if (K === "ATTENDEE") {
        const email = value.replace(/^mailto:/i, "");
        const st = params.find((p) => p.toUpperCase().startsWith("PARTSTAT="));
        const map = { ACCEPTED: "accepted", DECLINED: "declined", TENTATIVE: "tentative" };
        cur.guests.push({ email, status: map[st?.split("=")[1]?.toUpperCase()] || "needsAction" });
      } else if (K === "RRULE") {
        const p = Object.fromEntries(value.split(";").map((kv) => kv.split("=")));
        if (!["DAILY", "WEEKLY", "MONTHLY", "YEARLY"].includes(p.FREQ)) continue;
        cur.rrule = { freq: p.FREQ, interval: +p.INTERVAL || 1 };
        if (p.COUNT) cur.rrule.count = +p.COUNT;
        if (p.UNTIL) { const d = icsDate(p.UNTIL); if (d) cur.rrule.until = T.ymd(d.date); }
        if (p.BYDAY && p.FREQ === "WEEKLY") cur.rrule.byday = p.BYDAY.split(",").map((x) => BYDAY.indexOf(x.slice(-2))).filter((x) => x >= 0);
      }
    }
    return { name, events };
  }

  window.CalIcs = { exportIcs, importIcs };
})();
