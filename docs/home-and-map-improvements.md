# Public home page and map page — improvements

Status: proposal, nothing built. Prepared 29 November 2026.
Companion to [area-summary-design.md](area-summary-design.md), which covers the ward summaries on the map page.
Images are in [home-and-map/](home-and-map/). A clickable mockup of the new home page, with the Light | Dark switch, is
[home-and-map/home-new-mockup.html](home-and-map/home-new-mockup.html) (open it in a browser from this folder).

---

## 1. Public home page (`/`)

### 1.1 What it is today

`/` → `master.views.slummap` → `master/templates/slummapdisplay.html`, styled by `static/css/city_cards.css`, filled by
`static/js/slummapdisplay.js` from `GET /graphs/card/all/`. Production (master) differs from this by a few lines only.

| Today (desktop) | Today (phone) |
|---|---|
| ![](home-and-map/home-now-desktop.jpg) | ![](home-and-map/home-now-mobile.png) |

What doesn't work:
- **Colour.** Navy `#1e4d8c` and bright blue `#3a7bd5` filled pill buttons, two per card and repeated on every
  card, plus full-width blue bars on the city-wide cards. The buttons are the loudest thing on the page, louder
  than the numbers. Body text is near-black `#111`.
- **It doesn't say where we work.** Nine city names in alphabetical order; no state, no sense of geography.
- **Two lists for one thing.** "Slum Survey" cards and a separate "City-wide Survey" sidebar with different card
  designs.
- **Cards missing.** Sangli (101 slums) and Ichalkaranji are in `/graphs/card/all/` and in the 653 total at the top,
  but get no card. The header says 653 slums; the cards add up to 552.
- **Numbers without labels that mean much.** "57 / 57 SLUMS SURVEYED" in large type with small caps labels; the
  stats bar uses four coloured icon tiles.

### 1.2 Proposal — every city on one screen, light and dark

All 14 cities, the totals and the map of India fit on one screen with no scrolling at the common laptop and desktop
sizes. Checked in the browser at 1366×768 (the page gets 1366×657 inside the browser), 1440×900 and 1920×1080, with
the map at all-India and zoomed into a state. The page follows the device's light/dark setting, and a
Light | Dark switch in the header overrides it.

| Light | Dark |
|---|---|
| ![](home-and-map/home-new-light-1366.jpg) | ![](home-and-map/home-new-dark-1366.jpg) |
| ![](home-and-map/home-new-light-1366-up.jpg) | ![](home-and-map/home-new-dark-1366-mh.jpg) |

More: 1920 [light](home-and-map/home-new-light-1920.jpg) · [dark](home-and-map/home-new-dark-1920.jpg);
1440 [light](home-and-map/home-new-light-1440.jpg) · [dark](home-and-map/home-new-dark-1440.jpg);
phone [light](home-and-map/home-new-mobile-light.png) · [dark](home-and-map/home-new-mobile-dark.png);
the map close up [light](home-and-map/india-map-light.png) · [dark](home-and-map/india-map-dark.png).

**Colours (owner's direction, 2026-11-29).** No black, no pure white and no bright colours: plain, soft colours.
Blue and yellow are Shelter's secondary colours and are used sparingly.
- **Page and cards**: a soft sage-grey page and off-white cards with thin grey-green lines.
- **Text**: dark grey-green, never black.
- **Buttons** ("Open map", All India, Login) and the selected theme: a plain light-grey fill with a thin border.
- **Blue** (secondary): the states we work in on the map, slum-level work (icon and coverage bar), and the line
  under the selected state tab.
- **Yellow** (secondary): the callout bars on the map, city-wide work (icon, bar, map dot). Never used for text.
- **No pill shapes**: state filters are plain tabs with an underline; icons are small rounded squares; corners
  stay at 6–10px.

| Use | Light | Dark |
|---|---|---|
| Page / cards | `#e9ece8` / `#f6f7f4`, lines `#d9ddd6` | `#202020` / `#2a2a2a`, lines `#383838` |
| Headings, numbers | `#353b37` | `#ededed` |
| Body / secondary text | `#4f5651` / `#78807a` | `#cfcfcf` / `#a3a3a3` |
| Buttons, selected theme | `#e2e6df` (hover `#d5dbd2`), border `#c6ccc4` | `#333333` (hover `#3d3d3d`), border `#4a4a4a` |
| Blue (states we work in, slum-level, selected tab) | `#34429a`, soft `#e1e4f0` | `#8a92d4`, soft `#3a3a40` |
| Yellow (callout bars, city-wide) | `#e8b923`, soft `#f4ead0`, icon `#7a5c00` | `#e9bd16`, soft `#3d3720` |
| Other states / borders | `#c3c8c1` / `#f6f7f4` | `#575757` / `#2a2a2a` |

Dark mode is plain neutral greys with the same blue and yellow toned down. Light is the default. The blue and yellow
are read off the "Our presence across geographies" artwork; replace them with exact brand values if there is a
brand guide. In dark mode the logo is shown inverted (CSS filter) until a white logo file exists.

Layout:

1. **Left: "Our presence across geographies"** (the wording of the existing artwork) with an outline map of
   India (owner's choice, 2026-11-29):
   - Every state drawn in grey with white borders; Maharashtra, Uttar Pradesh and Tamil Nadu filled blue.
   - A callout for each of the three states, like the artwork: dashed leader line, blue dot, yellow bar, state
     name and number of cities.
   - A dot for each city: white for slum-level work, yellow for city-wide work.
   - **Click a state** (or its callout, or its tab): the map zooms into that state, the callouts hide, the
     state's cities are listed beside the map with their icons, and the cards on the right show only that state.
     An **All India** button appears at the top of the map card and zooms back out. Keyboard: the states are
     focusable and open with Enter/Space.
   - Under the map, at all-India: the icon key and "Click a state to see its cities."
   - Boundaries: DataMeet India community, `States/Admin2` (CC BY 4.0, so the credit line under the map is
     required) and `Country/india-composite.geojson` (CC-0), described by DataMeet as following the official
     boundary of India as per the Survey of India. Before it goes live, have someone at Shelter compare the drawn
     outline with the Survey of India outline map, since a wrong border on a public Indian website is a legal issue.
   - One static SVG (simplified to about 4 km, ~100 KB before gzip): [home-and-map/india-map.svg](home-and-map/india-map.svg).
     Serve it from `static/` (no map library, no tiles, no external host, CSP unchanged); colours come from CSS
     variables, so one file serves both themes.
   - City dots use the centre of each city's boundary (`City.shape`). Mohanlalganj City's boundary is empty, so
     its dot uses the town's coordinates (26.687° N, 80.981° E) until the boundary is fixed.
2. **Right: the four totals** in one row (slums surveyed, households surveyed, people, toilets built), then the state
   tabs (All cities 14 · Maharashtra 9 · Uttar Pradesh 4 · Tamil Nadu 1, underline on the selected one) with the
   icon key, then the cities grouped by
   state, five cards per row. Each state heading gives its households surveyed (Maharashtra 2,97,024,
   Uttar Pradesh 29,904, Tamil Nadu 548; they add up to the 3,27,476 total). Maharashtra takes two rows; Uttar
   Pradesh and Tamil Nadu share the third. The zoomed state's list beside the map repeats its households surveyed.
3. **Cards**: the type icon and the city name; "273 of 299 slums surveyed" with a thin blue bar; "1,11,906 households
   surveyed"; one
   **Open map** button. **The Dashboard link is removed** (owner's decision).
   - **Slum-level work** (house icon, blue): Pune, Thane, Navi Mumbai, PCMC, Kolhapur, Panvel, Sangli,
     Pune District, Ichalkaranji, Saharanpur, Nilgiri District.
   - **City-wide work** (map icon, yellow): Banthara Town, Mohanlalganj City, RamSanehi Ghat. Their card reads
     "Whole town surveyed" with a full yellow bar.
   - **Households surveyed on every card**, including the city-wide towns: Mohanlalganj City 11,241, Banthara Town
     8,855, RamSanehi Ghat 5,878, and Ichalkaranji 5,550. `/graphs/card/all/` returns no household figure for these
     four, but the household survey table has them (distinct households in `graphs.HouseholdData` per city, checked
     2026-11-29). The card endpoint has to add them (backend change) so the cards, the state totals (Maharashtra
     2,97,024, Uttar Pradesh 29,904, Tamil Nadu 548) and the overall total (3,27,476) all agree. Sangli has no
     household survey yet ("Households not published").
   - **Card sizes follow the number of cards** (owner's request): each section takes as many columns as fit with
     cards at least 175px wide (150px on a phone), then balances the rows (9 cards → 5 + 4, never 7 + 2). When a
     section has fewer cards than fit in a row (a filtered state, Tamil Nadu's single city), each card stays at most
     320px wide instead of stretching. Recomputed on resize and on every filter change. See `useCardGrid` in
     [ui-plan.md](ui-plan.md) §4.1.

Theme switch: `prefers-color-scheme` by default; the switch sets `data-theme="light|dark"` on `<html>` and remembers
the choice in `localStorage` (wrapped in try/catch, so blocked storage just falls back to the device setting).

### 1.3 Data needed (and data to fix first)

| Need | Where it comes from | Problem found |
|---|---|---|
| State of each city | `City.state_name` / `CityReference.state_name` | Unreliable: `City.state_name` is empty or "None" for Pune, PCMC, Kolhapur, Navi Mumbai, Sangli, Thane and Panvel; spellings "Maharahstra", "Uttarpradesh", "UP", "TamilNadu"; Nilgiri District's `CityReference.state_name` says "Maharastra" (it is in Tamil Nadu). |
| City-wide cards | hardcoded in `slummapdisplay.html` | Banthara Town, Mohanlalganj City, RamSanehi Ghat are typed into the template. |
| Card figures | `/graphs/card/all/` | Sangli and Ichalkaranji come back but are not shown; Sangli has no household figure. |
| City dots on the map | centre of `City.shape` | Mohanlalganj City's boundary is empty (centroid 0, 0); the mockup uses the town's coordinates. |

Recommended: clean `City.state_name` to three exact values (Maharashtra, Uttar Pradesh, Tamil Nadu) through the
admin, then group by it. Until then the page can use a fixed city → state lookup in the view. The map's state
names come from the SVG (DataMeet's `ST_NM`), so the lookup must use the same three spellings.

Also decide: should Sangli and Ichalkaranji get cards? Is "Toilets" in the totals "toilets built" (it sums
`count_of_toilets_completed` plus hardcoded 1282 Sangli, 3952 Pune, 14 Donje in `slummapdisplay.js`)? Both
labels in the mockup assume yes.

### 1.4 Build notes

- Same URL, same view; template, CSS and JS change. Keep `/graphs/card/all/` as the only data call.
- `city_cards.css` → replace its palette variables; keep the iOS WKWebView fixes already in
  `slummapdisplay.js` (plain `XMLHttpRequest`, scripts at the bottom).
- India map: the static SVG inline in the template, each worked-in state a focusable path with `role="button"`
  and a `<title>`; dots drawn from the card data (city → lat/lon from `City.shape`). Zoom = animate the SVG
  `viewBox` to the state's `getBBox()` (about 0.4 s, none with `prefers-reduced-motion`). Chips, callouts and the
  map share one filter. Keep the DataMeet credit line.
- Card button: `Open map` → `/city::<name>` (today's "Spatial Data"). No Dashboard link on the public home page.
- Work type per city (slum-level / city-wide): today the three city-wide cards are hardcoded in the template. Add
  it to the card data (a field on `City`, or a fixed list in the view) so the icon and the map dot colour come
  from one place.
- VAPT (content.md §3.4): no inline handlers; city names via `.textContent`; nonce on any inline script.
- Mobile: header, title, map, stats (2×2), state tabs, then two cards per row (see the phone mockups).
- One screen: keep the card to four short lines; test at 1366×657, 1440×789 and 1920×969 viewport sizes.

---

## 2. Map page (`/city::<name>`) — further improvements

The new map page layout (full-window map, list and analysis panels that can swap sides, phone sheet) and the
staff page colour options are in [map-and-staff-design.md](map-and-staff-design.md).

Beyond the ward summaries. Ordered by value for effort. "Seen" = checked in the code or on the running page today.

### Quick fixes

| # | Change | Why | Seen |
|---|---|---|---|
| 1 | **Close the login-only layer gap.** `get_component` checks `Metadata.authenticate` only for sponsor layers, so household layers marked login-only (Annexure I, Tahsildar approval, "Opposed by Local", Hut survey status, Toilet by SA (SBM)) reach anonymous visitors when a slum has answers. | Internal data on a public page. | `component/views.py` ~line 797 |
| 2 | **Fix the legend typo**: "Now in Slum redevlopment" → "Now in slum redevelopment". | First thing a visitor reads. | `static/js/city_wise_map.js:458` |
| 3 | **Quieter breadcrumb**: today bold, underlined, bright-blue links. Use the panel's blue, no underline until hover, "›" separators. | Matches the new home page and panel. | slum screenshot |
| 4 | **Clean slum descriptions**: e.g. "243190 sq.mt.." (double full stop, no digit grouping). | Public text. | Ganesh Nagar page |

### Next

| # | Change | Why |
|---|---|---|
| 5 | **Phone layout.** Today the map is ~270 px wide on a phone, the right panel falls off-screen and the login button is off-screen. Put the panel under the map, full width, collapsible. | Field staff and partners open links on phones. See `home-and-map/map-now-mobile.png`. |
| 6 | **Links that keep the level.** The URL stays `/city::Thane` while you click into a ward or slum, so you can't send someone a link to "96 Electoral Ward". Add `?aw=…&ew=…&slum=…` with `history.replaceState`, and open that level on load. | Sharing a ward with a corporator or funder. |
| 7 | **Find a slum by name on the map.** The slum table under the map has a search box, but it doesn't move the map. A type-ahead in the panel header that zooms to the slum. | 483 slums in Pune; nobody knows the ward of each. |
| 8 | **"Survey age" view.** A toggle that shades each slum by the year most of its families were surveyed (light = recent, dark = old, one colour). | 84% of surveyed slums are 5+ years old; this shows where to re-survey first. |
| 9 | **Map upload date.** Record date and user on each KML upload (design §7.3). | Today map layers have no date; every map figure says "not recorded". |

### Later

| # | Change | Why |
|---|---|---|
| 10 | Colour wards by the "Where to act first" measure (design phase 2). | See the pattern without reading. |
| 11 | Show one ticked layer (water points, toilet blocks) across a whole ward. | Today layers only draw inside one slum. |
| 12 | Download a ward's public summary as CSV. | Ward offices and partners ask for the numbers. |
| 13 | Marathi / Hindi labels for the panel and legend. | Community and ward-office readers. |

---

## 3. Decisions needed

1. ~~Tile map or outline map?~~ Decided: outline map of India. Still needed: someone at Shelter checks the drawn
   border against the Survey of India outline before launch.
2. Cards for Sangli and Ichalkaranji: show or keep hidden? (The mockup shows them, so the cards add up to the 653 total.)
3. Label for the toilets total: "toilets built"?
4. Who cleans `City.state_name` (three exact values), and fixes Mohanlalganj City's empty boundary?
5. Which map-page items to take next (suggested: 1–4 now, then 5–7).
6. Dark mode: follow the device setting with the switch (as mocked), or light only for now?
