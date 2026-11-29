# Map page and staff pages — design

Status: proposal, nothing built. Prepared 29 November 2026.
Follows the home page design ([home-and-map-improvements.md](home-and-map-improvements.md) §1.2): same colours, same
buttons, light by default, grey dark mode, no pill shapes. Build plan: [ui-plan.md](ui-plan.md).
Images: [map-page/](map-page/). Clickable mockups: [map-page/map-mockup.html](map-page/map-mockup.html)
(`?level=city|ward|slum&theme=light|dark&swap=1&view=phone`) and [map-page/staff-preview.html](map-page/staff-preview.html)
(`?opt=A|B|C&theme=dark`).

All mockups use the running app: the map images are captured from the live map page (restyled to our colours) and
every figure comes from the local database (Pune; admin ward Kothrud Bawdhan; slum Kishkindha Nagar, Paud Road).

---

## 1. Map page (public) — what opens after "Open map"

### 1.1 Layout

One screen, no page scrolling at any size. The map fills the window under a 56px top bar; two panels float on it.

**City (Pune), light**
![](map-page/desk-city-light.jpg)

**City, dark**
![](map-page/desk-city-dark.jpg)

**Admin ward (Kothrud Bawdhan), light** — dark: [image](map-page/desk-ward-dark.jpg)
![](map-page/desk-ward-light.jpg)

**Slum (Kishkindha Nagar), light** — dark: [image](map-page/desk-slum-dark.jpg)
![](map-page/desk-slum-light.jpg)

Panels swapped: [image](map-page/desk-city-light-swap.jpg).
Phone, city: [insights open](map-page/phone-city-light-insights.png) · [closed, slum list](map-page/phone-city-light-list.png) ·
[insights as side panel](map-page/phone-city-light-side.png); ward and slum use the same names.

- **Top bar**: logo; breadcrumb (Home › Pune › Kothrud Bawdhan › Prabhag no.11 › Kishkindha Nagar, Paud Road), each part
  a link up a level; one search box for any slum, ward or city; Light | Dark; Login.
- **Boxes, not one long list**: both panels are made of boxes that open and close with an arrow (like today's
  component box). Only the first box in each panel is open at the start; the rest show a one-line summary
  ("3 findings", "13 figures", "662 use a block"), so the panel is never crowded.
- **Toggles, not checkboxes**: every layer is a toggle switch (square-cornered, blue when on) with its colour and count.
- **List panel** (300px). City and ward level: **the slum list comes first** (owner's priority): a search box and
  "sort by" (most households, name, oldest survey) at the top, then every slum in the area (423 in Pune) with its
  ward, households surveyed and survey year, filling the panel. At the bottom, one **More** drop-down holds the rest:
  admin wards (or electoral wards), the map key with toggles, and filters. [Image with More open](map-page/desk-city-light-more.jpg).
  - Slum: two tabs. **Map layers** (default): the layer groups as plain checkboxes with a colour square and the count
    (Occupancy, Ownership, Type of house, Toilets, Water, Roads and drains…), plus "Find a layer or house number".
    **Slums nearby**: the other slums in the same electoral ward.
  - Clicking a list row = clicking that area on the map (map zooms, panels change level).
- **Analysis panel** (360px): the summary for the current level.
  - City and wards: the area summary from [area-summary-design.md](area-summary-design.md) (totals, date rows, What
    stands out, Where to act first, Key numbers, By topic).
  - Slum: description, totals (people estimate, houses on the map, households surveyed, houses per hectare), survey
    dates, stacked bars for occupancy, toilets and type of house, key numbers against the electoral ward, and
    "How this slum compares" (opens the compare pop-up). Footer: **View factsheet**, **Download**.
- **Swap sides**: a button in each panel header moves the list and analysis panels to the other side; the choice is
  remembered for the visitor. Each panel can also be hidden to see the whole map.
- **Map**: zoom buttons beside the analysis panel; a small legend at the bottom for what is drawn (city/ward: slum
  with household survey, slum without survey, ward boundary; slum: the ticked layer's colours and the boundary).
- **Phone** (same at city, admin ward and electoral ward): the map takes the top 42% of the screen. Below it, the
  insights panel is open by default; its × closes it and shows the slum list (with search, sort and the More
  drop-down) in the same place; at slum level the layers boxes. An **Insights** button on the map reopens the
  insights as a side panel from the right (88% wide, map dimmed behind it). Images: `map-page/phone-<level>-<theme>-<insights|list>.png`,
  side panel `map-page/phone-city-light-side.png`.

### 1.2 Map colours

City and ward maps keep **today's colours** (owner's decision): light green ward fills with pale borders, red for
slums with household data, blue for slums without, yellow for slums now in redevelopment, with the same legend
wording as today. Only the slum level uses the new palette for houses (occupied blue `#34429a`, locked yellow
`#e8b923`, unoccupied grey `#c3c8c1`, slum boundary yellow). Panels, buttons and text follow the home page palette.
In dark mode the satellite image is dimmed slightly; panels use the grey dark palette.

### 1.2a Colour options for the panels (light theme)

The map imagery and layer colours stay as in 1.2; only panels, top bar and buttons change. Compare with
[map-page/map-mockup.html](map-page/map-mockup.html) `?pal=blue|light|graphite|sand` (no `pal` = soft grey-green).
Images: `map-page/desk-<level>-light-<pal>.jpg`.

| Option | Top bar | Panels / page | Buttons | Image |
|---|---|---|---|---|
| Blue (as the staff home page on `home-insights`) | white | white / `#eef2f6` | filled blue `#3d6a96` | [city](map-page/desk-city-light-blue.jpg) |
| Soft grey-green (current mockups) | `#f6f7f4` | `#f6f7f4` / `#e9ece8` | light grey | [city](map-page/desk-city-light.jpg) |
| Light, blue accents (staff option C) | `#fbfbfa`, yellow line under it | `#fbfbfa` / `#eef0ee` | light grey; blue for selected | [city](map-page/desk-city-light-light.jpg) |
| Graphite (staff option F) | graphite `#34383d`, yellow line under it | `#fafafa` / `#eceded` | light grey; blue for selected | [city](map-page/desk-city-light-graphite.jpg) |
| Warm sand (staff option D) | sand `#e6dfd2` | `#faf8f4` / `#efebe4` | sand | [city](map-page/desk-city-light-sand.jpg) |

**Panels coloured too.** These also colour the panel title bars, the box headers, the figure tiles, the More
bar and the footer, and mark the open box with a coloured left edge. List items and text stay on the light body
so they remain easy to read. Mockup: `?pal=navy|graphitefull|steel|sage|ochre|split`.

| Option | Top bar | Panel titles | Box headers / tiles | Open-box edge | Image |
|---|---|---|---|---|---|
| Navy and sand | navy `#2f3a6b`, yellow line | navy, light text, yellow line under | pale blue `#e8e9f2` / sand `#f3efe7` | yellow | [city](map-page/desk-city-light-navy.jpg) |
| Graphite panels | graphite `#34383d`, yellow line | graphite `#3e4349`, light text | light grey `#eceeef` / `#f2f3f3` | yellow | [city](map-page/desk-city-light-graphitefull.jpg) |
| Staff-home blue | `#315779` | `#3d6a96`, light text | pale blue `#e6eef6` / `#f1f5f9`; filled blue buttons | blue | [city](map-page/desk-city-light-steel.jpg) |
| Sage green | deep sage `#4b5d52`, yellow line | soft sage `#dbe4d7` | `#edf1ea` / `#f0f3ee` | sage | [city](map-page/desk-city-light-sage.jpg) |
| Soft yellow | pale yellow `#f6efd9`, yellow line | `#f4ead0` | `#faf5e6` / `#f8f5ec` | yellow | [city](map-page/desk-city-light-ochre.jpg) |
| Blue list, yellow summary | soft grey-green, yellow line | list panel pale blue `#e1e4f0`, summary pale yellow `#f4ead0` | tinted to match each panel | blue / yellow | [city](map-page/desk-city-light-split.jpg) |

Dark mode is the same plain grey for every option. Pick one palette for public and staff pages together.

### 1.3 Improvements over the earlier concept images

The earlier AI-generated concepts (left slum list, right "Statistical Atlas", mobile layer sheet) are the starting
point. Changes:
- Only real, dated figures. The concepts showed numbers with no source ("Data completeness 91%", "Slum development
  rate +3%", "Average income", "Structures condition 15% poor"); the plan shows only measures we can compute and
  says how old they are.
- No browser-bar "status pills" or decorative badges; quiet panels so the map stays the focus.
- One search box for everything instead of three.
- Layers as toggle switches with a colour square and a count, inside boxes that open one at a time, instead of
  everything open at once.
- Panels can swap sides and hide; the list always shows the next level down.
- Same design at every level, so city → ward → slum feels like one page.

---

## 2. Staff pages (after login)

### 2.1 What exists on `feature/home-insights`

- **Shell** (`templates/admin/base.html`, `templates/admin/nav_icons.html`): a fixed 240px left menu grouped by
  labels (Admin, Analytics, Accounts, Reports, Tools, Archived) with line icons from one SVG sprite; a floating top
  bar (rounded, light shadow) with the menu toggle and the user menu; a title + breadcrumb row; the menu collapses
  and slides in on phones.
- **Staff home** (`master/templates/home/…`, `static/js/home_insights.js`): KPI cards and chart cards in bands, city
  selector, paging between bands, placeholders while each part loads.
- Colours: blue menu gradient `#315779 → #2a4b6c`, page `#eef2f6`, accent `#3d6a96`, chart series blue/orange/teal.

The structure (icon menu + floating top bar + bands of cards) is good and stays. The question is colour.

### 2.2 Colour options

Same layout and content in each; only colours change. Compare them one at a time with
[map-page/staff-preview.html](map-page/staff-preview.html) `?opt=A…F&theme=light|dark`. Rule for C–F: a neutral base
carries the page; Shelter blue and yellow (secondary) appear only for "where you are", the one main button per page
and the charts.

![Option F, graphite (recommended)](map-page/staff-F.jpg)

| Option | Menu | Page / cards | Blue used for | Yellow used for |
|---|---|---|---|---|
| A — as built ([image](map-page/staff-A.jpg)) | blue gradient | blue-grey / white | everything | — |
| B — all light ([image](map-page/staff-B.jpg)) | off-white | off-white | charts | charts |
| C — light, blue accents ([image](map-page/staff-C.jpg)) | off-white `#f6f7f5` | `#eef0ee` / `#fbfbfa` | current page, main button, charts | line under the top bar, charts |
| D — warm sand ([image](map-page/staff-D.jpg)) | sand `#e6dfd2` | `#efebe4` / `#faf8f4` | main button, charts | current-page marker, charts |
| E — Shelter blue ([image](map-page/staff-E.jpg)) | deep blue `#2c3672` | `#eceef3` / `#fafbfc` | menu, charts | main button, marker, charts |
| **F — graphite (recommended)** | graphite `#34383d` | `#eceded` / `#fafafa` | current page `#3f4a7e`, main button `#34429a`, charts | marker, charts |

Why F: the darker neutral menu frames the work area the way the branch's blue menu does (which you liked in A),
without making blue the main colour; blue then means "you are here / do this", and yellow "this one". C is the
lighter alternative if a light menu is preferred.

Dark mode (all options, [image](map-page/staff-dark.jpg)): plain greys — page `#1f1f1f`, menu `#262626`, cards
`#2a2a2a`, text `#ececec`; charts grey-blue `#9aa5b8`, yellow `#cfa83a`, grey `#555`; the yellow marker stays.

Change needed: the `--shell-*` variables at the top of `templates/admin/base.html`, the `--home-*` variables in
`master/templates/home/styles.html`, and the chart series order (blue, yellow, grey). No layout change.

### 2.3 Light and dark on every page

- Public pages: the switch in the top bar; default light; remembered per visitor.
- Staff pages: the same switch in the floating top bar; the shell and the staff home read one `data-theme`
  attribute on `<html>`, so every Django admin page under the shell follows it.

---

## 3. Decisions needed

1. Staff colours: shortlisted C (light with blue accents) and F (graphite) — pick one.
2. Map page: list on the left and analysis on the right by default (as mocked), with swap available?
3. Slum level: "Map layers" or "Slums nearby" as the default tab (mocked: layers).
4. ~~Phone layout~~ Decided: map on top, insights below by default, close for the slum list, Insights button for a side panel.
