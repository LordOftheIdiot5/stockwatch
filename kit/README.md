# nordl-kit

The shared look for every Nordl site: colours, type, cards, labels, source lines, freshness dots,
status pills, buttons and the sidebar navigation pattern.

**Rule: copy, don't link.** Each site keeps its own copy of `v1/nordl-kit.css` and loads it from
its own domain. A change to the kit never reaches a site until that site copies the new version
and passes its own checks, so one bad update cannot break every platform at once.

Per site, set only the accent:

    :root { --nk-accent: var(--nk-stocks); --nk-accent-ink: #061a33; }

| Piece | Class |
|---|---|
| Card with label, value, meaning, dated source | `nk-card` + `nk-label`, `nk-value`, `nk-meaning`, `nk-source` |
| Platform metric | `nk-big` |
| Evidence state | `nk-chip nk-chip--state` |
| Project or page status | `nk-status` (`data-state="active"` for live) |
| Freshness | `nk-fresh[data-fresh=fresh|old|archive]` with a `nk-dot` inside |
| Buttons | `nk-button`, `nk-button--ghost` |
| Sidebar | `nk-side-group`, `nk-side-title`, `a[aria-current=page]` |

Logo: `../brand/nordl-intelligence.svg` (compass, NORDL, INTELLIGENCE). Platform logos keep
their own product word in the same family.

Versions: `v1` = 6 Dec 2026, first release with the nordl.dev left-menu homepage.
