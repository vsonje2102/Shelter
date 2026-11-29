# Area summary — design for the city / admin ward / electoral ward panel

Status: **design, not built.** Approved approach: **A** (precompute one summary row per slum, add them up).
Every number and screenshot below comes from the local copy of the live database on 29 Nov 2026,
rendered into the real `city_wise_map.html` page. The panel in the screenshots is a mockup injected
into `#right-panel`; it is the target the build should match.

Screenshots live in [`docs/area-summary/`](area-summary/). File names: `<city>-<level>-now.jpg` (today),
`<city>-<level>-new.jpg` (proposed, full page), `<city>-<level>-panel.png` (proposed panel, full length, 2×).

---

## 1. Why

On the public map, clicking a **slum** opens a rich right panel (40+ layers, counts, factsheet). Clicking the
**city**, an **admin ward** or an **electoral ward** shows only the name, a description, the ward-office or
elected-representative contact, and the slum list. The right panel is empty at those levels.

![Thane, admin ward level today](area-summary/thane-admin-now.jpg)

The goal: at every level above the slum, the right panel tells a visitor (city official, corporator,
funder, Shelter staff) **what stands out in this area, where to act first, and how old the data is**,
built only from the layers and household data that are already public on each slum.

### Goals
- Show a summary at city, admin ward and electoral ward level, inside the existing right panel.
- Every figure equals the sum of what a visitor sees by clicking each slum in that area.
- Every figure carries its date, and says when the data is old or missing.
- Add a small date line and an optional comparison at slum level without changing the slum panel.
- Turn the feature on per city.

### Non-goals (v1)
- Colouring wards/slums on the map by a measure. (Phase 2.)
- Drawing a layer across a whole ward when ticked. (Phase 2; the Structure layer is ~343k features.)
- Any new household-level or internal data on the public map.
- Quality-of-living (QOL) scores, the `/dashboard/` cards, or anything from `graphs.views.get_dashboard_card`.

### Anti-goals (would make this a failure even if it works)
- A ward total that doesn't match the sum of its slum panels.
- A figure shown without its date, or a 2016 survey presented as current.
- Wording that ranks or blames a named representative ("worst ward"). Cards state the fact and the comparison;
  no alarm tags, warning icons or warning colours.
- Slowing down the slum panel, or breaking breadcrumb / slum-list navigation.

---

## 2. Approaches considered

| | How | Upside | Cost | Decision |
|---|---|---|---|---|
| **A** | Nightly job (and each KML upload) saves one `SlumSummary` row per slum; the area endpoint adds rows up | Instant at city level; dates stored with each row; ward = Σ slums by construction | One new table (user runs `makemigrations`/`migrate`); numbers up to a day behind | **Chosen** |
| B | Compute the area on click, cache in `APICache` | No new table | First open of Pune (423 slums) runs the household analysis 423 times; prod PostgreSQL is older; stale cache | Rejected |
| C | Add totals to `/admin/slummapdisplay/<city>/` | No extra request | Slows every map load (already 1.6 MB for Thane); ties new work to the oldest view | Rejected |

---

## 3. What the analysis found (drives the rules below)

1. **Coverage is partial.** Thane: 34 of 204 active slums have house footprints. Pune: 301 of 423. Every
   area figure must say how many slums it covers.
2. **`HouseholdData.submission_date` is not the survey date.** It is when the row was loaded. In slum 1282,
   4,529 rows are stamped 7 Sep 2021 (a bulk import) while their own `Date_of_survey` answer says 2018.
   Across the 306 surveyed slums in Pune + Thane, the main survey year differs from the load year in **175**.
   The survey date must come from `rhs_data["Date_of_survey"]`, falling back to `submission_date` only when
   the answer is missing or invalid (25,954 rows fall back).
3. **Most answers are old.** Pune: 81% of household answers are 5+ years old. Thane: 82%. Bhim Nagar,
   Ghorpadi: surveyed mostly in 2016.
4. **Some questions were barely asked.** Electricity: answered by 80 of 51,990 surveyed households in Thane,
   775 of 1,17,241 in Pune. Rates from such questions must be suppressed.
5. **A raw read of the survey differs from the slum panel.** For slum 1282 the raw answer "Use CTB" counts
   4,245; the panel shows 4,560 because `kobotoolbox.get_household_analysis_data` re-maps SBM installments
   and merges `ToiletConstruction` (status 6). So the summary must reuse the panel builder, not re-derive.
6. **Some areas have too few children to compare.** Dhole Pati Road has 51 slums but only 2 electoral wards;
   comparing two wards says nothing. Thane's electoral wards mostly hold one slum each.
7. **Absence on the map is ambiguous.** No water point drawn may mean private taps, not no water. Gap
   measures are therefore only built for households whose survey answer says they lack the facility.

---

## 4. Data: `component.SlumSummary` (new model)

One row per slum, rebuilt by the job. Public numbers only.

```python
# component/models.py  (Django 3.0.7 on prod: use django.contrib.postgres.fields.JSONField, not models.JSONField)
class SlumSummary(models.Model):
    slum = models.OneToOneField("master.Slum", on_delete=models.CASCADE, related_name="summary")
    built_at = models.DateTimeField()
    houses_mapped = models.IntegerField(default=0)          # Structure child_count
    households_surveyed = models.IntegerField(default=0)    # distinct HouseholdData.household_number
    slum_area_size = models.FloatField(default=0)           # hectares inside the slum boundary on the map (§5.1)
    layers = JSONField(default=dict)    # {"<Metadata.name>": {"section": str, "type": "C"|"F", "value": float, "unit": "count"|"m"|"households"}}
    measures = JSONField(default=dict)  # {"<measure key>": {"num": float, "den": float, "answered": int}}  see §5
    survey_main_year = models.IntegerField(null=True)       # median of survey dates (see §7)
    survey_first = models.DateField(null=True)
    survey_last = models.DateField(null=True)
    survey_old_share = models.FloatField(null=True)         # share of rows surveyed > 5 years before built_at
    survey_date_fallbacks = models.IntegerField(default=0)  # rows with no usable Date_of_survey
    map_date = models.DateField(null=True)                  # stays null until §7.3 ships
```

- `layers` holds exactly what the anonymous slum panel shows: for type `F`, `len(child)`; for type `C`, the
  `metric` value (converted to metres when `unit == "km"`) or `child_count`. Sponsor (`S`) layers and any
  `Metadata.authenticate=True` layer are never stored.
- Internal-only `Component.has_known_issue` / `SubjectStructureMapping` are never read.
- No "toilet records" date. The latest `mastersheet.ToiletConstruction` completion date is internal and is not
  stored or shown anywhere (owner's decision, 2026-11-29).

---

## 5. Measures

All counts are sums over slums. **Counts always include every slum** (so they match the slum panels).
**Rates (%) only include slums where at least half of the surveyed households answered that question**
(`MIN_ANSWERED = 0.5`); otherwise the rate shows "few answers".

| Key | Shown as | Numerator | Denominator | Source |
|---|---|---|---|---|
| `ctb_dependence` | Households still using a toilet block | `Remaining Use CTB's` | `Own Toilet Available` + `Household Toilet under SBM` + `Remaining Use CTB's` | Survey (+ toilet records, as on the panel) |
| `ctb_far` | Toilet-block users living 100 m+ from the nearest block | houses in `Remaining Use CTB's` whose footprint centroid is > 100 m from every `Community toilet block` / `Group Toilet` / `Public toilet outside slum` in the slum | `Remaining Use CTB's` | Survey + map |
| `no_tap` | Households without their own tap | answered − (`HH's using Individual connection` + `HH's using  Pipeline - Household tap`) | all `Households Using Water Sources` answers | Survey |
| `no_tap_far` | No own tap, 50 m+ from a mapped water point | answered-water houses not in `Individual connection`, centroid > 50 m from every standpost / hand pump / well / tank / borewell | water answers | Survey + map |
| `open_dumping` | Households dumping waste in the open / gutter / canal | `Open space` + `Along/Inside canal` + `Inside gutter` + `Roadside` + `Along/Inside lake` | all waste answers | Survey |
| `near_hazard` | Houses within 15 m of open garbage or open defecation | Structure centroids within 15 m of `Location of the Open garbage` / `Open defecation areas` | `houses_mapped` | Map |
| `unpaved` | Road length that is unpaved | `Kutcha road` + `Kharanja` length | all road lengths | Map |
| `open_drain` | Drain length that is open gutter | `Open Gutter` + open nali lengths | all drain lengths | Map |
| `kutcha_house` | Households in kutcha houses | `Kutcha` | `Pucca` + `Semi-pucca` + `Kutcha` | Survey |

**Who counts in the three map-based rates** (`ctb_far`, `no_tap_far`, `near_hazard`) — settled after review (my call):
- A slum enters a rate only if it has the facility layer mapped (≥1 toilet block for `ctb_far`, ≥1 water point for
  `no_tap_far`, ≥1 open-garbage/open-defecation feature for `near_hazard`) **and** at least 50% of its relevant
  surveyed households match a house footprint (`MIN_MATCHED = 0.5`). Otherwise the slum contributes to no count or
  rate for that measure, and the card/ranking says "based on N of M slums".
- Denominators count only footprint-matched households in those slums. Store `num`, `den`, `matched` and a
  `has_layer` flag per measure in `SlumSummary.measures`.
- Reason: without this, a ward "stands out" just because its taps or blocks were mapped and its neighbours' were not
  (in Pune + Thane only 138 of 335 footprinted slums have standposts mapped; 276 have toilet blocks).

**No toilet data** (e.g. Ichalkaranji, in `HIDE_SBM_CITY_IDS`, where the post-SBM section is hidden): the toilet
measures are absent; the default ranking measure falls back to the first measure that has data, in the §5 table order.

Layer-name lists (copy exactly; note double spaces in some names) are in the prototype constants
`CTB_LAYERS`, `WATER_POINT_LAYERS`, `HAZARD_LAYERS`, `PUCCA_ROADS`, `KUTCHA_ROADS`, `CLOSED_DRAINS`,
`OPEN_DRAINS`, `OPEN_DUMPING`, `WASTE_ANSWERS` — reproduced in §12.

Distances: geography distance on Structure centroids (`ST_DWithin(geog, geog, metres)`), the same
EPSG:4326 → geography approach as `graphs.analyse_data.get_road_coverage`. House ↔ household matching uses the
household number normalised like `_wbNormalizeHouseKey` (strip leading zeros from numeric numbers).

**Electricity** is listed in "By topic" but never used for an insight in v1: answered by <2% of households.

### 5.1 Key numbers (context, never an insight)

A fixed list shown in every area panel, "Here" next to the parent area ("Admin ward", city name). The city panel
has one column. Every layer below is `authenticate=False` and already on the public slum panel (checked
2026-11-29: metadata ids 25, 26, 44, 47, 48, 59, 62, 77, 101, 205, 217, 218). Counts get no comparison.

| Key | Shown as | Value | Which slums count |
|---|---|---|---|
| `own_toilet` | Own toilet (incl. SBM) | (`Own Toilet Available` + `Household Toilet under SBM`) ÷ toilet answers | ≥50% answered |
| `sbm_built` | Toilets built under SBM | Σ `Household Toilet under SBM` (count) | all |
| `want_toilet` | Want their own toilet | Σ `Yes, interested in HH toilet` (count; survey answer, may include households that have since built one) | all |
| `per_block` | Households per toilet block | Σ `Remaining Use CTB's` ÷ Σ toilet blocks (`CTB_LAYERS`) | block mapped and ≥50% answered |
| `own_tap` | Own tap | `water_individual` ÷ water answers | ≥50% answered |
| `per_point` | No-tap households per water point | Σ (water answers − own tap) ÷ Σ water points | point mapped and ≥50% answered |
| `d2d` | Door-to-door pickup | `HH's using Door to door waste collection` ÷ waste answers | ≥50% answered |
| `per_bin` | Houses per garbage bin | Σ `houses_mapped` ÷ Σ `Location of the Garbage bins` | bin mapped |
| `tenement_density` | Houses per hectare | Σ `houses_mapped` ÷ Σ `slum_area_size` | footprints mapped |
| `tenants` | Tenants | `Tenant` ÷ (`Own house` + `Tenant`) | ≥50% answered |
| `locked` | Locked or empty houses | (`Locked house` + `Unoccupied house`) ÷ (+ `Occupied house`) | ≥50% answered |
| `shops` | Shops on the map | Σ `Shops` (count) | all |
| `poles` | Light poles per 100 houses | 100 × Σ `Location of the Light pole` ÷ Σ `houses_mapped` | pole mapped |

A row is left out when neither the area nor its parent has a value. Pune city reads: own toilet 49%, 67 households
per block, own tap 89%, door-to-door pickup 24%, 287 houses/ha, tenants 15%, locked or empty 19%. The slum page's
"How this slum compares" table adds five of these rows (own toilet, households per block, door-to-door pickup, tenants, houses per
hectare) below the six measure rows, never bold.

**Slum area size (`slum_area_size`)** — how much land a slum covers, in hectares.
- Measured from the slum boundary already drawn on the public map (`Slum.shape`): PostGIS gives the area inside
  the outline in square metres (`ST_Area(shape::geography)`), divided by 10,000.
- 1 hectare = 10,000 sq m, about a 100 m × 100 m square, or 2.5 acres.
- Example: Ganesh Nagar/ Pareira Nagar/Shastri Nagar's boundary encloses 2,43,190 sq m = **24.3 hectares**, the
  same figure its page description gives ("covers an area of 243190 sq.mt.").
- It is the whole area inside the boundary, lanes and open ground included, not just the land under houses.
- Shown as the "N hectares · land inside slum boundaries" figure in the area header, and used for houses per
  hectare (`tenement_density`, the same idea as `gen_tenement_density` on the old dashboard). Houses per hectare
  only uses slums whose house footprints are mapped; otherwise unmapped land would count with zero houses on it.
- Name follows `get_slum_area_size_in_hectors` in `graphs/analyse_data.py`. That function reads the surveyed
  approximate area from `rim_data`; this field uses the map boundary instead, because every mapped slum has one and
  it is already public.

Everything else in §5.1 is already in `layers`.

---

## 6. Insight rules ("What stands out")

Run when the area endpoint is called, on the summed rows.

1. **Children** = the area's admin wards (city), electoral wards (admin ward) or slums (electoral ward).
   If an area has **fewer than 4** child wards, compare its **slums** instead (Dhole Pati Road → 51 slums).
2. A child **stands out** on a measure when `child.rate >= 1.5 × area.rate` **and** the affected count is
   ≥ 50 households/houses (≥ 500 m for lengths).
3. Order by affected count (lengths ÷ 10). Show at most **3 cards**, at most **one per child** and **one per
   measure**.
4. Card text: `<Child>: <count> <measure phrase> (<child %> vs <area %> for <the area>).` Footer: source
   (Household survey / Map layers / Survey + map) and dates (§7).
5. An electoral ward with **one slum** shows no cards; it shows "This ward has one slum: how it compares"
   (slum vs admin ward vs city, bold when ≥ 1.5× the admin ward and ≥ 5 points higher).

"**Where to act first**": children ranked by the **count** for one measure (dropdown; default = the measure of
the first card, else `ctb_dependence`). Top 5, each with count · rate (or "few answers"), a thin muted bar, and
the child's survey year with "N yrs old" when old. Clicking a row = clicking that ward/slum on the map.

"**Key numbers**": §5.1, after the ranking.

"**By topic**": Toilets, Water, Waste, Roads, Drainage, Houses, Electricity — collapsed rows with a one-line
summary; expanded, each layer's total and "in N slums". Topics with no data are not rendered.

---

## 7. Dates

### 7.1 Survey date per household row
```
surveyed_on = rhs_data["Date_of_survey"][:10]  if it parses as YYYY-MM-DD,
                                                   is on/after 2010-01-01 and
                                                   is not after submission_date + 1 day
              else submission_date.date()        (counted in survey_date_fallbacks)
```
`Date_of_survey` values seen: `"2018-02-27"`, `"2026-11-24T18:30:00.000Z"`, `"None"`, empty.

### 7.2 What is shown
- **Slum page**: one line of grey text under the slum description (`#mapdesc`), above the breadcrumb. **Nothing is
  added to the right panel**; the slum panel stays exactly as today:
  **Survey data:** collected 2015–2022, mostly in 2016 (10 years ago). **97%** of the answers are more than 5 years old.
  <u>How this slum compares</u> (a link on its own line below)
  Only the survey period and the old-answer share; no map-date line at slum level. The link opens the compare
  table (§6 rule 5 rows plus the §5.1 rows) in a pop-up: the same Bootstrap modal the page already uses for
  "View Tabular Data" (see §10).
  "(N years ago)" appears only when the main year is more than 5 years back; a single-year survey shows one year.
- **Area header** (label/value rows: grey label, dark value): `Coverage` **44 of 51** slums mapped · `Survey` 2012–2026 · **91%** of answers 5+ yrs old ·
  `Map` date not recorded. (Every slum mapped: "all N slums mapped"; one slum:
  "its one slum is mapped".)
- **Each card**: last line `Household survey · survey 2017–2023, oldest 9 yrs old`; map-only cards say
  `Map layers · map date not recorded`.
- **Each ranking row**: `Survey 2017, 9 yrs old`.
- "Old" = more than **5** years before today (`OLD_YEARS = 5`), shown as **bold text** in the normal ink colour:
  no icon, no colour (colour alone would also fail colour-blind readers).

### 7.3 Map date (follow-up, needs a migration)
Map layers have no date today. Proposal: in `kml_upload` success, write `(slum, metadata, uploaded_at, uploaded_by)`
to a small new model (name to match the codebase, e.g. `component.LayerUpload`), and set
`SlumSummary.map_date` to the latest upload for that slum. Until then every map figure says "Map date: not recorded".

---

## 8. Building the rows: the job

- New module `component/jobs/slum_summary.py` with `run(recorder, params=None)`, following
  `graphs/jobs/dashboard_update.py`. Register `"slum_summary": "component.jobs.slum_summary:run"` in
  `notification/services/registry.py` and seed a `JobDefinition` (`expected_times="23:30"`, daily — after
  `avni_daily_sync` at 22:00 and `dashboard_update` at 23:00 on the 1st/16th).
- For each active slum (`status=True`, `current_status` not in `inactive`/`sra`/`road_widening`):
  1. Call `component.views.get_component` with a `RequestFactory().get(f"/component/get_component/{id}", {"geom": "panel"})`
     and `request.user = AnonymousUser()`. This is the exact public payload, so the totals match by construction.
     (Or extract the builder into a function both call — preferred if the refactor is small.)
  2. Read `layers` and the `F` child lists (`Remaining Use CTB's`, `HH's using Individual connection`,
     the `Households Using Water Sources` answers) from that payload.
  3. Run the three distance measures in one SQL statement per slum (prototype query in §12).
  4. Read survey dates (§7.1).
  5. `update_or_create` the row. One slum failing must not stop the run (`item.mark_failed`).
- Scope: build rows only for cities in `AREA_SUMMARY_CITY_IDS` (launch value: Pune `1`, Thane `8`). Adding a city
  to the list makes the next nightly run build it; run `run_job slum_summary` with `{"city_ids": [...]}` to build at once.
- Params: `{"slum_ids": [...]}` / `{"city_ids": [...]}` for partial rebuilds.
- Also rebuild one slum after a successful `kml_upload` and after "Refresh Components" (in a thread or by
  queueing a `run_job` with `slum_ids`, so the upload response isn't slowed).
- Prod PostgreSQL is older than 9.5: avoid `ON CONFLICT`; compute medians in Python (not `percentile_disc`
  if the server version lacks it); PostGIS `ST_DWithin`/`ST_Centroid`/`ST_Collect` on geography are fine.
- Runtime on the local DB: panel payloads for 626 slums took 732 s of request time (avg 1.2 s, max 8.2 s),
  about 3 min at 4-way concurrency; a cached payload returns in ~0.02 s. Distance SQL for all slums ≈ 2 s.

---

## 9. The endpoint

`GET /component/area-summary/?level=city|aw|ew|slum&id=<id>` → JSON. Public (no login), GET only.

- Reads `SlumSummary` rows for the area (`slum__electoral_ward__administrative_ward__city_id`, etc.), sums
  them, applies §5–§7, returns the structure the panel renders. Never returns household numbers or
  per-household anything.
- Cached through `APICache` with its own endpoint namespace (pattern: `component/get_ward_wise_data_api.py`),
  shared anonymous key, TTL 1 h. Invalidate the city's keys when the job finishes.
- 404 for unknown id; 400 for bad `level`; 403/empty when the city is not in `AREA_SUMMARY_CITY_IDS`.
- Allowlist the response keys in code and test that nothing else appears (guards §4's boundary).

Response (real, Thane → Lokmanya Sawarkar Nagar, trimmed):

```json
{
  "level": "aw", "id": 130, "name": "Lokmanya Sawarkar Nagar", "parent": "Thane",
  "slums": 20, "mapped": 15, "surveyed": 15, "houses": 30854, "households": 30768,
  "dates": {"survey_from": 2017, "survey_to": 2021, "old_share": 0.86,
            "map_date": null},
  "slum_area_size": 107.0,
  "children_kind": "electoral wards",
  "insights": [
    {"measure": "ctb_dependence", "child": "81 Electoral Ward", "child_id": 1013, "count": 2970,
     "rate": 0.67, "area_rate": 0.44, "source": "survey", "years": [2018, 2018]},
    {"measure": "open_dumping", "child": "96 Electoral Ward", "child_id": 1028, "count": 2027,
     "rate": 0.28, "area_rate": 0.18, "source": "survey", "years": [2018, 2018]},
    {"measure": "ctb_far", "child": "83 Electoral Ward", "child_id": 1015, "count": 355,
     "rate": 0.31, "area_rate": 0.09, "source": "survey+map", "years": [2020, 2020]}
  ],
  "ranking": {"measure": "ctb_dependence", "rows": [
    {"name": "81 Electoral Ward", "id": 1013, "count": 2970, "rate": 0.67, "year": 2018}, "…"]},
  "measures": {"ctb_dependence": {"count": 11355, "rate": 0.44, "slums_used": 15}, "…": {}},
  "key_numbers": {"parent": "Thane",
    "here":   {"own_toilet": 0.56, "sbm_built": 6039, "want_toilet": 7465, "per_block": 114, "own_tap": 0.92,
               "per_point": 16, "d2d": 0.20, "per_bin": 1115, "tenement_density": 327, "tenants": 0.25, "locked": 0.13,
               "shops": 2727, "poles": 4},
    "parent_values": {"own_toilet": 0.47, "per_block": 126, "own_tap": 0.90, "…": 0}},
  "topics": [{"name": "Toilets", "summary": {"blocks": 100, "still_use_block": 11355},
              "items": [{"layer": "Community toilet block", "value": 97, "unit": "count", "slums": 15}, "…"]}]
}
```
(Child ids are illustrative; use the real `ElectoralWard.id`.)

---

## 10. Frontend

New files only, plus a few call sites. No change to how the slum panel is built.

- `static/js/area_summary.js` — `showAreaSummary(level, id)`, `hideAreaSummary()`, `showSlumSummary(slumId)`.
  Renders `#area-summary` as the **last child of `#right-panel`**, hides the panel's other children while it is
  shown (remembering each one's previous inline `display`), restores them in `hideAreaSummary()`.
- `static/css/area_summary.css` — styles from the mockup (`docs/area-summary/` + prototype `panel_mock.js`).
  Must set its own `font-size`/`line-height` on `p`, `li`, `td`: the page's global `p` style is far larger.
- Load both from `city_wise_map.html` after `master_map_boundaries.js` (and after jQuery / `csrf.js`).
- `master.views.city_wise_map` passes `show_area_summary` (city id in `AREA_SUMMARY_CITY_IDS`) as a hidden
  input, like `#hide_sbm`. When off, `area_summary.js` does nothing.

Call sites (all in existing files, one line each):

| Where | Call |
|---|---|
| `initMap12()` success (first city load) | `showAreaSummary("city", cityId)` |
| `City.prototype.click` (end) | `showAreaSummary("city", cityId)` |
| `AdministrativeWard` click handler (end) | `showAreaSummary("aw", _this.id)` |
| `ElectoralWard` click handler (end) | `showAreaSummary("ew", _this.id)` |
| `Slum` click handler (start) | `hideAreaSummary()` |
| `generate_filter()` (end) | `showSlumSummary(slumId)` — inserts `#as-slum-summary` (survey line + "How this slum compares" link) after `#mapdesc`, and builds the `#as-compare-modal` pop-up. Nothing goes into `#right-panel` |
| `Breadcrumbs.breadcrumb_onClick` (end, after the "leaving slum level" cleanup) | re-show the summary for the level now in `objBreadcrumb.val` |

Breadcrumb gotcha: when leaving a slum via the breadcrumb, `breadcrumb_onClick` fires the ward click
**first** and then runs cleanup that removes `#right-panel.active` and clears `#compochk`. The summary must be
re-shown after that cleanup, or the panel loses its border.

Look (match the existing layer panel; the first mockup was rejected as too colourful):
- White background, 1px grey dividers (`#dde3e8`), body text `#2c3e50`, secondary text `#6b7780`, headings and
  area names in the panel's existing dark blue `#1a5276`. Nothing else is coloured.
- No icons and no tinted boxes: no warning triangle, no clock, no "Needs attention" tag, no coloured card border.
- Header: eyebrow (level · parent), name, "N slums · N mapped · N surveyed", a 2×2 grid of plain numbers
  (houses on the map, households surveyed, slum area in ha, houses per hectare), then the date rows (§7.2).
- Sections in order: What stands out (plain list split by thin lines) → Where to act first (bar `#9fb3c4` on
  `#edf1f4`, 4px) → Key numbers (table, small grey group labels Toilets / Water / Waste / Houses and streets) →
  By topic (bordered rows, no arrows) → footer.
- Compare tables mark a stand-out value with **bold** only.
- Slum page: the survey line sits under the description at 13px, grey (`#6b7780`) with the two key figures in
  dark bold. Below it, "How this slum compares" as a normal underlined page link (`#2471a3`).
- The pop-up reuses the page's own "View Tabular Data" modal so it looks the same: clone `#myModal`
  (`master/templates/city_wise_map.html`), as `generate_RIM()` in `city_wise_map.js` does; id `as-compare-modal`;
  title "How this slum compares"; body `<table class="table table-striped" style="font-size:12px">` with bold
  row labels, numbers right-aligned, columns Slum / Admin ward (or Elect. ward) / City; a one-line grey note under
  the table; the modal's own Close button. Opened with `data-toggle="modal" data-target="#as-compare-modal"`.
- `hideAreaSummary()` and the breadcrumb "leaving slum level" path also remove `#as-slum-summary` and
  `#as-compare-modal`, since `#mapdesc` is reused at every level.

Behaviour:
- Clicking a ranking row or a card's area name = `parse_data[...].obj.shape.fire('click')` for that ward, or
  the existing slum click for a slum (same as clicking it on the map).
- "How this slum compares" is closed until clicked; the pop-up covers the page and nothing on the page moves.
- While the endpoint loads: a one-line "Loading summary…" in the panel; on error: "Summary not available" and
  the panel stays as today.

VAPT rules (content.md §3.4): no inline `<script>`, no `on…=` handlers (use delegated `$(document).on`), all
slum/ward names written with `escapeHtml()` or `.text()` (they are user-entered), no new external host (CSP
unchanged), no API key. Run `python manage.py test --settings=shelter.test_settings`.

---

## 11. Walkthrough with real data

### Thane → Lokmanya Sawarkar Nagar → 96 Electoral Ward → Ganesh Nagar/ Pareira Nagar/Shastri Nagar

| Level | Today | Proposed |
|---|---|---|
| City | ![](area-summary/thane-city-now.jpg) | ![](area-summary/thane-city-new.jpg) |
| Admin ward | ![](area-summary/thane-admin-now.jpg) | ![](area-summary/thane-admin-new.jpg) |
| Electoral ward | ![](area-summary/thane-electoral-now.jpg) | ![](area-summary/thane-electoral-new.jpg) |
| Slum | ![](area-summary/thane-slum-now.jpg) | ![](area-summary/thane-slum-new.jpg) |

Panels at full length: [city](area-summary/thane-city-panel.png) · [admin ward](area-summary/thane-admin-panel.png) ·
[electoral ward (one slum, compare table)](area-summary/thane-electoral-panel.png) ·
[slum survey line](area-summary/thane-slum-survey-line.png) · [compare pop-up](area-summary/thane-slum-compare-open.png) ·
[slum page with the pop-up open](area-summary/thane-slum-open.jpg)

Key figures: Thane covers 34 of 204 slums; 82% of answers 5+ yrs old. Wagle Estate: 7,476 households still use a
toilet block (82% vs 53%). Lokmanya Sawarkar Nagar: 81 Electoral Ward 2,970 (67% vs 44%). Slum 1282: 1,748 still
use a block (24%), 28% dump waste in the open vs 18% for the admin ward; survey mostly 2018.

### Pune → Dhole Pati Road → Prabhag no.21 Electoral Ward → Bhim Nagar, Ghorpadi

| Level | Today | Proposed |
|---|---|---|
| City | ![](area-summary/pune-city-now.jpg) | ![](area-summary/pune-city-new.jpg) |
| Admin ward | ![](area-summary/pune-admin-now.jpg) | ![](area-summary/pune-admin-new.jpg) |
| Electoral ward | ![](area-summary/pune-electoral-now.jpg) | ![](area-summary/pune-electoral-new.jpg) |
| Slum | ![](area-summary/pune-slum-now.jpg) | ![](area-summary/pune-slum-new.jpg) |

Panels: [city](area-summary/pune-city-panel.png) · [admin ward (2 electoral wards → compares slums)](area-summary/pune-admin-panel.png) ·
[electoral ward](area-summary/pune-electoral-panel.png) · [Toilets topic open](area-summary/pune-electoral-topic-panel.png) ·
[slum survey line](area-summary/pune-slum-survey-line.png) · [compare pop-up](area-summary/pune-slum-compare-open.png)

Key numbers, Prabhag 21 vs Dhole Pati Road: 42 vs 51 households per toilet block; 260 vs 319 houses/ha; 23% vs
21% locked or empty. Bhim Nagar has 10% door-to-door pickup against 34% for its electoral ward.

Key figures: Pune covers 301 of 423 slums; 81% of answers 5+ yrs old. Kasba Visheambagwada: 3,188 households
still use a toilet block (86% vs 51%). Prabhag 21: Bhim Nagar, Ghorpadi 456 households in kutcha houses (68% vs
32%); its toilet and water rates are hidden (fewer than half answered); survey mostly 2016.

---

## 12. Prototype

The numbers above were produced by scratch scripts (not in the repo). The parts worth carrying over:

```python
CTB_LAYERS = ("Community toilet block", "Group Toilet", "Public toilet outside slum")
WATER_POINT_LAYERS = ("Location of the Water standposts", "Location of the Hand Pumps", "Location of the Wells",
                      "Location of the Water tanks", "Location of the Borewells",
                      "Location of Hand Pump Govt", "Location of the Borewell Govt")
# Not water points for this measure (private or not a supply point): "Location of Hand Pump Own",
# "Location of Borewell Own", "River". The prototype numbers above used the first five only (the Govt layers
# have no data in Pune or Thane).
HAZARD_LAYERS = ("Location of the Open garbage", "Open defecation areas")
PUCCA_ROADS = ("Coba road", "Farshi", "Paving block", "Concrete road", "Dambar road", "Cement/Concrete", "Interlocking")
KUTCHA_ROADS = ("Kutcha road", "Kharanja")
CLOSED_DRAINS = ("Existing Drainage Line", "New drainage line under SBM", "Closed gutter", "Drainage line 6inch",
                 "Drainage line 8inch", "Drainage line 10inch", "Drainage line 12inch", "Drainage line 18inch",
                 "Drainage line 24inch", "Drainage line 36inch", "Location of Pucca Closed Nali (Gutter)")
OPEN_DRAINS = ("Open Gutter", "Location of Kutcha Open Nali (Gutter)", "Location of Pucca Open Nali (Gutter)")
OPEN_DUMPING = ("HH's using  Open space", "Along/Inside canal", "Inside gutter", "Roadside", "Along/Inside lake")
WASTE_ANSWERS = OPEN_DUMPING + ("HH's using Door to door waste collection", "HH's using  ULB service",
                                "HH's using Garbage bin", "HH's using  Ghanta gaadi", "Other")
MIN_ANSWERED, MIN_MATCHED, STANDS_OUT, MIN_AFFECTED, MIN_CHILD_WARDS, OLD_YEARS = 0.5, 0.5, 1.5, 50, 4, 5
```

Distance query (per slum; `hh_cat` holds the household numbers from the panel's F child lists):

```sql
with t as (select st_collect(st_centroid(shape))::geography g from component_component
           where content_type_id = :slum_ct and object_id = :slum and metadata_id = any(:ctb_ids)),
     w as (... water point ids ...), z as (... hazard ids ...)
select
  sum(case when hc.housenumber is not null and t.g is not null and not st_dwithin(h.g, t.g, 100) then 1 else 0 end) ctb_far,
  sum(case when ha.housenumber is not null and hi.housenumber is null and w.g is not null
            and not st_dwithin(h.g, w.g, 50) then 1 else 0 end) no_tap_far,
  sum(case when z.g is not null and st_dwithin(h.g, z.g, 15) then 1 else 0 end) near_hazard
from (select regexp_replace(housenumber, '^0+(?=[0-9])', '') housenumber, st_centroid(shape)::geography g
      from component_component where content_type_id = :slum_ct and object_id = :slum and metadata_id = :structure_id
        and geometrytype(shape) in ('POLYGON','MULTIPOLYGON')) h
left join hh_cat hc on hc.housenumber = h.housenumber and hc.cat = 'ctb'
left join hh_cat hi on hi.housenumber = h.housenumber and hi.cat = 'own_tap'
left join hh_cat ha on ha.housenumber = h.housenumber and ha.cat = 'water_answered'
cross join t cross join w cross join z;
```

Checks the prototype passed for slum 1282 against the live panel: 1,748 "Remaining Use CTB's", 24 toilet blocks,
24 open garbage, 3 open-defecation areas, 39 water points, 29.3 km of road.

---

## 13. Tests to add

- Area totals equal the sum of the anonymous `get_component` panel badges for a fixture city (counts and lengths).
- Sponsor and `authenticate=True` layers never appear in `SlumSummary.layers` or the endpoint.
- Endpoint response keys match the allowlist; no household numbers in any value.
- Survey-date parsing: ISO date, ISO datetime, `"None"`, empty, future date, pre-2010 → fallback counted.
- Insight rules: 1.5× threshold, ≥50 affected, one card per child/measure, max 3; `<4` child wards → slums;
  one-slum electoral ward → compare table.
- Rate suppression below 50% answered ("few answers").
- Key numbers: each "per" figure skips slums without the facility mapped; a row with no value here or in the
  parent is omitted; count rows have no parent value.
- Feature flag off → endpoint refuses, JS renders nothing, page identical to today.
- Existing VAPT guard tests still pass.

---

## 14. Decided vs left to the builder

Decided in conversation: approach A; spatial layers + household survey data (no QOL, no dashboard reuse);
dates on everything; right panel only at area levels, slum panel untouched (slum line under the description);
existing look; existing functionality untouched; v1 read-only.

My calls (reviewable): thresholds in §12; neutral wording with no alert tag or icons, greys plus the panel's
blue only; the Key numbers list in §5.1; slum survey line under the description with a "How this slum compares" link
below it that opens the page's existing tabular-data pop-up (nothing added to the slum panel);
5-year "old" cut-off; median survey date as "mostly"; per-city flag; job at 23:30; map-based rates only over
slums with the layer and ≥50% footprint match (§5); launch cities Pune + Thane, job builds only flagged cities;
Govt hand pumps/borewells count as water points, Own ones and rivers do not; fallback ranking measure when a city
has no toilet data. Panel footer wording: "Hidden: sponsor and login-only layers".

Decided by the owner (2026-11-29): no "toilet records" date anywhere; `toilets_last_completed` is dropped.

Found during review, outside this design: `get_component` (`component/views.py` ~line 797) checks
`Metadata.authenticate` only for sponsor (`S`) layers, so household (`F`) layers marked login-only — Annexure I
status, Tahsildar approval, "Opposed by Local", Hut data collection survey status, "Toilet by SA (SBM)" — are
served to anonymous visitors when a slum has answers for them. None of the 627 Pune/Thane anonymous payloads
contained such answers, but other cities may. The summary never stores `authenticate=True` layers either way.

Left to the builder: whether to call the view through `RequestFactory` or extract the builder; CSS file vs
template partial; exact loading/error copy; how the job is triggered after a KML upload.

Phase 2 (separate design): colour the map by the selected ranking measure; draw a ticked layer across a ward
(points/lines only; Structure stays a number); map upload dates (§7.3).
