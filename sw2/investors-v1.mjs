import {countries, validatePublicSnapshot, filterInvestors, INVESTOR_ID} from "./investor-model.mjs?v=invest2";

const $ = id => document.getElementById(id);
const element = (tag, label) => {
  const node = document.createElement(tag);
  node.textContent = label;
  return node;
};

// menu-v2 supplies shared filtering, close controls and theme selection.
const toggle = document.querySelector(".sw2-menu"), drawer = $("sw2-drawer");
drawer.replaceChildren(...Array.from(document.querySelector(".sw2-nav").children, n => n.cloneNode(true)));
drawer.querySelectorAll("[id]").forEach(n => n.removeAttribute("id"));
toggle.addEventListener("click", () => {
  drawer.hidden = !drawer.hidden;
  toggle.setAttribute("aria-expanded", String(!drawer.hidden));
});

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

async function start() {
  const response = await fetch("data/investors-public-v1.json", {
    mode:"same-origin", credentials:"omit", redirect:"error", cache:"no-store", signal:AbortSignal.timeout(10000)
  });
  if (!response.ok) throw Error("Directory unavailable");
  const text = await response.text();
  if (text.length > 16000) throw Error("Unexpected response");
  workspace(await validatePublicSnapshot(JSON.parse(text)));
}
start().catch(() => {
  $("iv-content").hidden = true;
  $("iv-status").hidden = false;
  $("iv-status").textContent = "Investor directory unavailable. Reload to retry.";
});
