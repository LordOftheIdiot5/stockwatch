import {countries, validatePublicSnapshot, filterInvestors, INVESTOR_ID} from "./investor-model.mjs?v=invest2";

const $ = id => document.getElementById(id);
const element = (tag, label) => {
  const node = document.createElement(tag);
  node.textContent = label;
  return node;
};

// menu-v2 supplies shared filtering, close controls and theme selection.
function setupMenu() {
  const toggle = document.querySelector(".sw2-menu"), drawer = $("sw2-drawer");
  drawer.replaceChildren(...Array.from(document.querySelector(".sw2-nav").children, n => n.cloneNode(true)));
  drawer.querySelectorAll("[id]").forEach(n => n.removeAttribute("id"));
  toggle.addEventListener("click", () => {
    drawer.hidden = !drawer.hidden;
    toggle.setAttribute("aria-expanded", String(!drawer.hidden));
  });
}

function workspace(snapshot) {
  const search = $("iv-search"), country = $("iv-country"), roster = $("iv-roster");
  const title = $("iv-detail-title"), back = $("iv-clear");
  const params = new URL(location.href).searchParams.getAll("investor");
  let selected = params.length === 1 && INVESTOR_ID.test(params[0]) ? params[0] : "";
  let invalid = params.length > 0 && !selected;
  function render() {
    const matches = filterInvestors(snapshot, {query:search.value, country:country.value});
    $("iv-results").textContent = matches.length + " of " + snapshot.investors.length + " groups";
    roster.replaceChildren();
    for (const row of matches) {
      const li = document.createElement("li"), pick = document.createElement("button");
      pick.type = "button";
      pick.className = "iv-pick";
      pick.dataset.id = row.id;
      pick.setAttribute("aria-pressed", String(row.id === selected));
      pick.setAttribute("aria-controls", "iv-detail-title");
      pick.append(element("small",row.id),element("span",row.name),element("small",countries[row.country]));
      pick.onclick = () => { choose(row.id); title.focus(); };
      li.append(pick);
      roster.append(li);
    }
    if (!matches.length) roster.append(element("li", "No matching groups. Try a different name or country."));
    const group = snapshot.investors.find(r => r.id === selected);
    $("iv-caption").textContent = group ? group.id + " · " + countries[group.country] : "Disclosure coverage";
    title.textContent = invalid ? "Investor link unavailable" : group ? group.name :
      snapshot.investors.length + " groups across " + new Set(snapshot.investors.map(r => r.country)).size + " countries";
    $("iv-detail-state").textContent = invalid ? "Choose a group from the directory." :
      (group ? "No holdings have been published for this group." : "No holdings have been published for this directory.") +
      " Missing disclosures do not establish zero ownership.";
    back.hidden = !group && !invalid;
    $("iv-content").classList.toggle("iv-selected", !back.hidden);
    document.querySelectorAll("#iv-chart button").forEach(b => b.setAttribute("aria-pressed",String(country.value === b.value)));
  }
  function choose(id) {
    selected = id;
    invalid = false;
    const url = new URL(location.href);
    if (id) url.searchParams.set("investor",id);
    else url.searchParams.delete("investor");
    history.replaceState(null,"",url);
    render();
  }
  back.onclick = () => {
    const id = selected;
    choose("");
    (roster.querySelector('[data-id="' + id + '"]') || search).focus();
  };
  search.oninput = country.onchange = () => choose("");
  for (const [code,name] of Object.entries(countries)) {
    const count = snapshot.investors.filter(r => r.country === code).length;
    country.append(new Option(name,code));
    const button = document.createElement("button"), track = document.createElement("i");
    button.type = "button";
    button.value = code;
    button.onclick = () => {
      search.value = "";
      country.value = country.value === code ? "" : code;
      choose("");
      country.focus();
    };
    const fill = document.createElement("i");
    fill.style.width = (100 * count / snapshot.investors.length) + "%";
    track.append(fill);
    track.setAttribute("aria-hidden","true");
    button.append(element("span",name),track,element("b",count));
    $("iv-chart").append(button);
  }
  render();
  $("iv-status").hidden = true;
  $("iv-content").hidden = false;
}

async function loadDirectory() {
  const response = await fetch(new URL("../data/investors-public-v1.json",import.meta.url), {
    mode:"same-origin", credentials:"omit", redirect:"error", cache:"no-store", signal:AbortSignal.timeout(10000)
  });
  if (!response.ok) throw Error("Directory unavailable");
  const text = await response.text();
  if (text.length > 16000) throw Error("Unexpected response");
  return validatePublicSnapshot(JSON.parse(text));
}

// Keep the referring document live. Reconstructing a map URL would drop
// the active filters, share class or disclosure. A modified click can
// still open the ordinary public directory independently.
function openDirectory(event, link, parameter) {
  if (event.button || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey ||
      !window.HTMLDialogElement || document.querySelector("#iv-overlay")) return;
  event.preventDefault();
  const dialog = document.createElement("dialog"), frame = document.createElement("iframe");
  const back = element("button",parameter === "id" ? "Return to company" : "Return to map");
  dialog.id = "iv-overlay";
  dialog.setAttribute("aria-label","Investor directory");
  dialog.style.cssText = "padding:4px;width:min(100vw,1200px);height:94dvh;max-width:100vw;max-height:94dvh;background:#101b2b;border:1px solid #52728a;border-radius:12px;box-sizing:border-box";
  back.type = "button";
  back.style.cssText = "font:inherit;font-size:14px;color:#101b2b;background:#7de5d1;border:none;border-radius:8px;min-height:44px;padding:0 12px;cursor:pointer";
  back.onclick = () => dialog.close();
  frame.title = "Investor directory";
  frame.style.cssText = "display:block;border:0;width:100%;height:calc(100% - 52px);margin-top:8px";
  frame.referrerPolicy = "no-referrer";
  frame.src = link.href;
  frame.addEventListener("load", () => {
    frame.contentDocument?.addEventListener("keydown", e => {
      if (e.key === "Escape" && !e.defaultPrevented && dialog.open) dialog.close();
    });
  });
  const openedAt = location.href;
  dialog.onclose = () => {
    dialog.remove();
    // Native dialog return may already have run, or the user may have
    // chosen another control before the queued close event.
    if (location.href === openedAt && link.isConnected && document.activeElement === document.body) {
      link.focus({preventScroll:true});
    }
  };
  const standalone = element("a","Open page ↗");
  standalone.href = link.href;
  standalone.target = "_blank";
  standalone.rel = "noopener noreferrer";
  standalone.setAttribute("aria-label","Open investor directory in a new tab");
  standalone.style.cssText = "display:inline-flex;align-items:center;min-height:44px;color:white;margin-left:12px;font-size:14px";
  dialog.append(back,standalone,frame);
  document.body.append(dialog);
  dialog.showModal();
  back.focus();
}

// The directory is independent of disclosed ownership. Context is valid
// only for an exact current listing or map key from the local directory.
let directory;
export async function showInvestorDirectory(host, parameter, ids, onSelection) {
  const params = new URL(location.href).searchParams;
  const subject = params.getAll(parameter), requested = params.getAll("investor");
  const context = subject.length === 1 && ids.includes(subject[0]);
  const message = element("span","Holdings unpublished. ");
  const status = element("span","Checking directory…");
  host.replaceChildren(message, status);
  try {
    directory ||= loadDirectory();
    const data = await directory;
    if (!status.isConnected) return;
    const group = context && requested.length === 1 && INVESTOR_ID.test(requested[0]) &&
      data.investors.find(g => g.id === requested[0]);
    status.textContent = group ? "Directory selection only. " :
      requested.length ? "Investor link unavailable. " : "";
    const link = element("a",group ? "View " + group.name + " in directory" : "Browse investor directory");
    link.href = new URL("../investors.html",import.meta.url);
    if (group) {
      link.search = "?investor=" + group.id;
      onSelection?.(group.id);
    }
    link.style.cssText = "display:inline-flex;align-items:center;min-height:44px;color:inherit;text-decoration:underline;overflow-wrap:anywhere";
    link.onclick = event => openDirectory(event,link,parameter);
    host.append(link);
  } catch {
    status.textContent = "Investor directory unavailable.";
  }
}

if ($("investor-workspace")) {
  setupMenu();
  loadDirectory().then(workspace).catch(() => {
    $("iv-content").hidden = true;
    $("iv-status").hidden = false;
    $("iv-status").textContent = "Investor directory unavailable. Reload to retry.";
  });
}
