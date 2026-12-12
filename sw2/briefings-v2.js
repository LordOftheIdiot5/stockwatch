import {$,drawer,nf,longDay} from "./common-v2.js";

// Daily and weekly Nordl Intelligence editions, read from the hub's public catalogue.
// The reports themselves stay on nordl.dev (kept unchanged there); this page lists them.
const CATALOG = "https://nordl.dev/intelligence/archive/editions.json";
const ARCHIVE = "https://nordl.dev/intelligence/archive/";
drawer();

const node = (tag, text, cls) => { const e = document.createElement(tag); if (text !== undefined) e.textContent = text; if (cls) e.className = cls; return e; };
const dateOK = d => typeof d === "string" && /^\d{4}-\d{2}-\d{2}$/.test(d) && new Date(d + "T00:00:00Z").toISOString().slice(0, 10) === d;
// Only links into the nordl.dev archive are shown.
const hubUrl = u => { try { const x = new URL(u); return x.protocol === "https:" && x.host === "nordl.dev" && x.pathname.startsWith("/intelligence/") && !x.username && !x.password ? x.href : null; } catch { return null; } };
const label = r => r.kind === "weekly" ? "Week " + r.date + " to " + r.weekEnd : r.date;
const pretty = d => { try { return longDay(d); } catch { return d; } };

function clean(rows, kind) {
  if (!Array.isArray(rows)) return [];
  return rows.filter(r => r && r.kind === kind && dateOK(r.date) && hubUrl(r.html) && (kind !== "weekly" || dateOK(r.weekEnd)))
    .map(r => ({...r, html: hubUrl(r.html), pdf: r.pdf ? hubUrl(r.pdf) : null}))
    .sort((a, b) => b.date.localeCompare(a.date));
}

function actions(r) {
  const wrap = node("span", undefined, "br-actions");
  const read = node("a", "Read"); read.href = r.html; read.target = "_blank"; read.rel = "noopener"; read.className = "nk-button nk-button--ghost";
  read.setAttribute("aria-label", "Read " + (r.kind === "weekly" ? "weekly" : "daily") + " briefing " + label(r) + " (opens nordl.dev)");
  wrap.append(read);
  if (r.pdf) {
    const pdf = node("a", "PDF"); pdf.href = r.pdf; pdf.className = "nk-button";
    pdf.setAttribute("download", "nordl-" + r.edition + ".pdf");
    pdf.setAttribute("aria-label", "Download PDF of briefing " + label(r));
    wrap.append(pdf);
  } else {
    wrap.append(node("span", "PDF not yet available", "br-nopdf"));
  }
  return wrap;
}

function table(host, rows, kind) {
  host.replaceChildren();
  if (!rows.length) { const tr = node("tr"), td = node("td", kind === "weekly" ? "No weekly editions yet." : "No daily editions yet."); td.colSpan = 3; tr.append(td); host.append(tr); return; }
  for (const r of rows) {
    const tr = node("tr"); tr.dataset.edition = r.edition;
    const first = node("td"); first.append(node("strong", kind === "weekly" ? "Week " + r.date : r.date), node("small", kind === "weekly" ? "Monday " + r.date + " to Sunday " + r.weekEnd : pretty(r.date)));
    const act = node("td"); act.append(actions(r));
    tr.append(first, node("td", kind === "weekly" ? "Completed-week evidence" : "Daily overview"), act);
    host.append(tr);
  }
}

function featured(host, r, kind) {
  host.replaceChildren();
  if (!r) { host.append(node("p", kind === "weekly" ? "No weekly edition yet." : "No daily edition yet.", "nk-source")); return; }
  host.append(node("span", kind === "weekly" ? "Latest weekly" : "Latest daily", "nk-label"), node("strong", kind === "weekly" ? "Week " + r.date : r.date),
    node("p", kind === "weekly" ? r.date + " to " + r.weekEnd : pretty(r.date), "nk-source"), actions(r));
}

async function start() {
  let data = null;
  try {
    const res = await fetch(CATALOG, {cache: "no-cache", credentials: "omit"});
    if (res.ok) data = await res.json();
  } catch { data = null; }
  const ok = data && data.schema === "nordl-intelligence-editions/v1";
  const daily = ok ? clean(data.daily, "daily") : [], weekly = ok ? clean(data.weekly, "weekly") : [];
  const pdfs = [...daily, ...weekly].filter(r => r.pdf).length;
  $("br-days").textContent = ok ? nf(daily.length) : "—";
  $("br-weeks").textContent = ok ? nf(weekly.length) : "—";
  $("br-pdfs").textContent = ok ? nf(pdfs) : "—";
  $("br-latest").textContent = ok && daily[0] ? daily[0].date : "—";
  $("pg-fresh").lastElementChild.textContent = ok ? (daily[0] ? "Latest edition " + daily[0].date : "No editions yet") : "Archive list unavailable";
  $("br-status").textContent = ok
    ? daily.length + " daily and " + weekly.length + " weekly editions kept unchanged on nordl.dev · " + pdfs + " with a PDF copy."
    : "The edition list could not be loaded right now. All editions are still on nordl.dev.";
  if (!ok) { const a = node("a", "Open the archive on nordl.dev ↗"); a.href = ARCHIVE; a.target = "_blank"; a.rel = "noopener"; $("br-status").append(" ", a); }
  featured($("br-feat-day"), daily[0], "daily");
  featured($("br-feat-week"), weekly[0], "weekly");
  table($("br-weekly"), weekly, "weekly");
  table($("br-daily"), daily, "daily");
}
start();
