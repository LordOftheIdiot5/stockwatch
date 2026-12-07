import {drawer} from "./common-v2.js";
const nextRoutes={"news.html":"news-desk-v2.html","calendar.html":"calendar-v2.html","data-products.html":"data-products-v2.html","research.html":"research-v2.html","health.html":"health-v2.html","welcome.html":"about-v2.html"};
for(const a of document.querySelectorAll(".sw2-nav a")){const h=a.getAttribute("href");if(nextRoutes[h])a.href=nextRoutes[h];if(a.getAttribute("href")==="about-v2.html"){for(const b of document.querySelectorAll(".sw2-nav a[aria-current]")){b.removeAttribute("aria-current");b.classList.remove("active");}a.classList.add("active");a.setAttribute("aria-current","page");}}
drawer();
