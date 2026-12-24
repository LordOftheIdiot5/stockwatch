import {drawer} from "./common-v2.js";
const routes={"unlisted.html":"unlisted-v2.html","directory.html":"directory-v2.html","search.html":"search-v2.html","intelligence.html":"intelligence-v2.html","investment-themes.html":"themes-v2.html#theme-sectors","investment-themes.html#theme-opportunity-radar":"themes-v2.html#theme-opportunity-radar","spreads.html":"spreads-v2.html","shorts.html":"shorts-v2.html"};
for(const a of document.querySelectorAll(".sw2-nav a")){const next=routes[a.getAttribute("href")];if(next){a.href=next;a.classList.remove("active");a.removeAttribute("aria-current");}}
drawer();
const links=[...document.querySelectorAll("[data-theme-view]")],panels=[...document.querySelectorAll("[data-theme-panel]")];
function sync(scroll=false){
 let el;try{el=document.getElementById(decodeURIComponent(location.hash.slice(1)))}catch{}
 const view=el?.closest("[data-theme-panel]")?.dataset.themePanel||"radar";
 for(const p of panels)p.hidden=p.dataset.themePanel!==view;
 for(const a of links){if(a.dataset.themeView===view)a.setAttribute("aria-current","true");else a.removeAttribute("aria-current");}
 for(const a of document.querySelectorAll(".sw2-nav a,.sw2-drawer a")){
  const href=a.getAttribute("href");if(href!=="themes-v2.html#theme-sectors"&&href!=="themes-v2.html#theme-opportunity-radar")continue;
  const active=view==="radar"?href.endsWith("#theme-opportunity-radar"):href.endsWith("#theme-sectors");a.classList.toggle("active",active);if(active)a.setAttribute("aria-current",view==="radar"?"location":"page");else a.removeAttribute("aria-current");
 }
 if(scroll&&el)requestAnimationFrame(()=>el.scrollIntoView({block:"start"}));
}
for(const a of links)a.addEventListener("click",e=>{e.preventDefault();const hash=a.getAttribute("href");if(location.hash!==hash)history.pushState(null,"",hash);sync(true);});
window.addEventListener("popstate",()=>sync(true));window.addEventListener("hashchange",()=>sync(true));sync(Boolean(location.hash));
document.querySelector(".sw2-top .nk-fresh").lastElementChild.textContent="Source-linked research";
