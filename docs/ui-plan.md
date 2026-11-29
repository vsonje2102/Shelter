# Public website in React — internal plan

Status: plan, nothing built. Prepared 29 November 2026.
Scope: the public pages of the Shelter website (home page, city map with ward summaries and slum panel), rebuilt
as a React app that talks to the existing Django backend. Staff pages (admin, mastersheet, dashboards, design
studio, AVNI console) stay in Django.

Related designs: [home-and-map-improvements.md](home-and-map-improvements.md) (home page, map page ideas),
[area-summary-design.md](area-summary-design.md) (ward summaries, slum survey line, compare pop-up).

---

## 1. Goals and non-goals

Goals
- The home page exactly as designed in `home-and-map-improvements.md` §1.2 (India map, one screen, black primary,
  blue and yellow secondary, light by default with a grey dark mode, card-count-aware grid).
- The city map page with the same behaviour as today, plus the ward summaries, the slum survey line and the
  compare pop-up.
- One code structure, one set of libraries and one coding style for every page we add later, so a contributor can
  open any feature folder and find the same files in the same places.
- Public pages work on a phone.

Non-goals (v1)
- Rewriting staff pages. They stay Django templates.
- Changing any backend data rule. The React app only reads public endpoints.
- Logins in React. "Login" links to the existing Django login.

Anti-goals
- Any internal-only field (mastersheet, login-only layers, sponsor layers) reaching the browser through the new app.
- Secrets in the frontend. Everything shipped to the browser is public; `REACT_APP_*` variables hold URLs and flags only.
- Breaking existing links (`/city::Thane` must keep working).

---

## 2. Stack and libraries

Tooling: Create React App (`react-scripts` 5) run through **react-app-rewired** with a `config-overrides.js`
(aliases, SASS rule), **Yarn**, **env-cmd** for per-environment `.env.<stage>` files, **plop** for code generation,
**ESLint 8** (flat config) + **Prettier 3**, **Husky 9** + **lint-staged**.

`package.json` (requirement file). Versions are the ones the plan is written against; see §11 for the upgrades we
recommend deciding on before the first commit.

```json
{
  "name": "shelter-ui",
  "private": true,
  "scripts": {
    "start": "env-cmd -f ./.env.dev react-app-rewired start",
    "start-qa": "env-cmd -f ./.env.qa react-app-rewired start",
    "build": "react-app-rewired --max-old-space-size=4096 build",
    "build:qa": "env-cmd -f ./.env.qa react-app-rewired --max-old-space-size=4096 build",
    "serve": "serve -s build",
    "generate": "plop --plopfile plop/plopFile.js",
    "lint": "eslint src",
    "lint:fix": "eslint src --fix",
    "format": "prettier --write \"src/**/*.{js,jsx,scss}\"",
    "test": "react-app-rewired test",
    "prepare": "husky"
  },
  "dependencies": {
    "react": "17.0.1",
    "react-dom": "17.0.1",
    "react-scripts": "5.0.1",
    "react-router-dom": "5.2.0",
    "history": "5.0.0",
    "react-helmet": "^6.1.0",
    "redux": "4.0.5",
    "react-redux": "7.2.2",
    "redux-thunk": "2.3.0",
    "bootstrap": "4.5.2",
    "reactstrap": "8.6.0",
    "classnames": "2.2.6",
    "react-feather": "~2.0.3",
    "react-loading-skeleton": "^3.4.0",
    "react-toastify": "7.0.3",
    "sweetalert2": "10.14.0",
    "sweetalert2-react-content": "^3.2.2",
    "react-select": "4.0.2",
    "react-hook-form": "6.15.1",
    "react-data-table-component": "6.11.2",
    "react-intl": "3.11.0",
    "intl-messageformat": "7.8.4",
    "leaflet": "1.6.0",
    "react-leaflet": "3.1.0",
    "react-apexcharts": "1.3.6",
    "apexcharts": "3.23.0",
    "axios": "0.21.1",
    "js-cookie": "^3.0.1",
    "secure-ls": "^1.2.6",
    "react-perfect-scrollbar": "1.5.5"
  },
  "devDependencies": {
    "react-app-rewired": "^2.1.6",
    "react-app-rewire-aliases": "^0.2.0",
    "env-cmd": "^10.1.0",
    "sass": "^1.63.0",
    "sass-loader": "^8.0.2",
    "serve": "^14.2.0",
    "plop": "^4.0.5",
    "eslint": "^8.57.0",
    "eslint-plugin-react": "^7.33.0",
    "eslint-plugin-react-hooks": "^4.6.0",
    "eslint-plugin-import": "^2.29.0",
    "eslint-plugin-unused-imports": "^3.0.0",
    "prettier": "^3.8.3",
    "husky": "^9.1.7",
    "lint-staged": "^16.4.0",
    "@testing-library/react": "^12.1.5",
    "@testing-library/jest-dom": "^5.17.0"
  },
  "lint-staged": {
    "*.{js,jsx}": ["eslint --fix", "prettier --write"]
  }
}
```

What each is for, and what we leave out:

| Purpose | Library | Notes |
|---|---|---|
| Components, layout grid | bootstrap 4 + reactstrap, classnames | Utility classes (`d-flex`, `mr-1`) and reactstrap `Card`, `Modal`, `Button`, `Row/Col`. |
| Routing | react-router-dom 5, history, react-helmet | Lazy routes; Helmet for page titles. |
| UI state | redux + react-redux + redux-thunk | Only for the shell: skin (light/dark), language, layout. Page data stays in the page. |
| Map | leaflet + react-leaflet | City map page (replaces the hand-written Leaflet in `city_wise_map.js`). The home page India map is a static SVG, no library. |
| Charts | react-apexcharts | Ward summary ranking bars if a chart is needed; most bars are plain CSS. |
| Tables | react-data-table-component | Slum list under the map; compare table in the pop-up is a plain reactstrap `Table`. |
| Forms | react-hook-form 6, react-select | Search box, filters. |
| Icons | react-feather | Plus our two work-type icons as inline SVG components. |
| Feedback | react-toastify, sweetalert2, react-loading-skeleton | Toasts for errors, skeletons while data loads. |
| Language | react-intl | `en` first, `mr` and `hi` files from day one. |
| HTTP, storage | axios, js-cookie, secure-ls | One `callWebService` wrapper; secure-ls only for viewer preferences. |

Left out on purpose (not needed for public pages): editors (draft-js, slate), file upload (uppy), calendars,
workflow diagrams, push notifications, Google sign-in, CASL. Add them only with a feature that needs them.

---

## 3. Folder structure

```
shelter-ui/
├─ config-overrides.js          aliases (@src, @core, @layouts, @styles, @utils, @hooks, @store, @configs), SASS rule
├─ eslint.config.js             flat config (§8)
├─ .prettierrc.js               §8
├─ .husky/pre-commit            yarn lint-staged
├─ .env.example                 REACT_APP_* names only, no values committed; .env.* are gitignored
├─ plop/
│  ├─ plopFile.js
│  └─ plop-templates/           page.hbs, card.hbs, service.hbs, context.hbs, route.hbs, uiPath.hbs, wsPath.hbs
├─ public/
│  ├─ index.html                no inline scripts (CSP)
│  └─ geo/india-map.svg         states + official outline (DataMeet, CC BY 4.0 / CC-0)
└─ src/
   ├─ index.js                  providers: Redux → Suspense(Spinner) → ThemeContext → IntlProviderWrapper → App + ToastContainer
   ├─ App.js                    <Router/>
   ├─ @core/                    shared base: do not put feature code here
   │  ├─ components/            breadcrumbs, spinner (Fallback/Loading), ui-loader, ripple-button, app-modal
   │  ├─ layouts/               PublicLayout (header + content), BlankLayout (errors)
   │  └─ scss/                  base, bootstrap overrides, components, dark skin
   ├─ layouts/
   │  ├─ PublicLayout.js        wraps @core/layouts/PublicLayout with our Header
   │  └─ components/            Header, ThemeSwitch, LanguageSwitch, AppNoDataFound, AppUILoader, ToastMessage,
   │                            HelpPopOver, WorkTypeIcon, StatBar, CardGrid
   ├─ views/
   │  ├─ home/                  §4.1
   │  ├─ cityMap/               §4.2
   │  └─ pages/misc/            NotFoundView, ErrorView
   ├─ router/
   │  ├─ Router.js              groups routes per layout, Suspense + guards
   │  ├─ UIPaths.js             every URL (§5)
   │  └─ routes/
   │     ├─ index.js            merges route arrays, exports DefaultRoute
   │     └─ PublicRoute.js      route objects; ends with // PLOP: ROUTES
   ├─ navigation/
   │  └─ header.js              header links array (Home, Login → Django)
   ├─ redux/
   │  ├─ actions/layout/        handleSkin, handleLanguage
   │  ├─ reducers/layout/       initialState from themeConfig / localStorage
   │  ├─ reducers/rootReducer.js
   │  └─ storeConfig/store.js
   ├─ configs/
   │  └─ themeConfig.js         app name, logo, layout.skin: 'light' (default), contentWidth
   ├─ app-utils/                app infrastructure
   │  ├─ app.constants.js       one default export `appConstants` (§6)
   │  ├─ app.utils.js           callWebService, storage, getAppMessage, getPageTitle
   │  ├─ app.messages.js        snake_case keys + <key>_toast_heading
   │  ├─ app.formatter.js       formatIndianNumber (1,11,906), formatPercent, formatDate, formatSurveyAge
   │  └─ app.geo.js             state codes, state ↔ city lookup, SVG viewBox helpers
   ├─ utility/
   │  ├─ hooks/                 useSkin, useWindowSize, useCardGrid (§4.1), useMapZoom
   │  └─ context/               ThemeColors, Internationalization (IntlProviderWrapper)
   └─ assets/
      ├─ scss/                  style.scss, theme-override.scss, variables/_variables.scss, home.scss, cityMap.scss
      ├─ images/                logo (black and white versions)
      └─ data/locales/          en.json, mr.json, hi.json
```

---

## 4. Features

Each feature is one flat folder under `src/views/<featureCamel>/` with PascalCase files ending in `View`,
`Service` or `Context`. A large feature may add sub-folders (`components`, `helper`) but keeps the same names.

### 4.1 `views/home/` — the home page (`/`)

| File | What it renders / does |
|---|---|
| `HomeView.js` | Page: Helmet title, `HomeContext.Provider`, loads data once via `HomeService.getCityCards`, lays out map card (left) and content (right). |
| `HomeContext.js` | `createContext()`; holds `selectedState` and `setSelectedState`. |
| `HomeService.js` | Service factory: `getCityCards(successCB, errorCB)` → `GET /graphs/card/all/`. |
| `HomeMapView.js` | "Our presence across geographies": inline India SVG, callouts, city dots, click/Enter on a state → `setSelectedState`, **All India** button, zoom via `useMapZoom`. |
| `HomeMapSideView.js` | Under the map: icon key + hint (all India) or the selected state's name, households surveyed and city list. |
| `HomeStatsView.js` | The four totals in one row (slums surveyed, households surveyed, people, toilets built). |
| `HomeStateFilterView.js` | State tabs with an underline (All cities · Maharashtra · Uttar Pradesh · Tamil Nadu) + work-type key. |
| `HomeCityGridView.js` | State sections with their headings (cities · households surveyed); uses `CardGrid`. |
| `HomeCityCardView.js` | One city: `WorkTypeIcon`, name, "273 of 299 slums surveyed" + bar (blue; yellow for city-wide), households surveyed, **Open map** button. No Dashboard link. |

Card sizing (`utility/hooks/useCardGrid.js`, used by `layouts/components/CardGrid.js`), the rule tested in the mockup:
- `fit = floor((width + GAP) / (MIN_CARD + GAP))` with `MIN_CARD` 175 px (150 px under 600 px), `GAP` 10 px.
- `rows = ceil(n / fit)`, `cols = ceil(n / rows)`: rows are balanced (9 cards → 5 + 4).
- If `cols < fit`, each column is at most `MAX_CARD` 320 px (one Tamil Nadu card does not stretch across the page);
  otherwise columns share the width equally.
- Recomputed on resize (via `useWindowSize`) and when the state filter changes.
- Uttar Pradesh (4) and Tamil Nadu (1) share one row in the all-India view, aligned to the five columns above.

One-screen rule: all 14 cities, totals and map visible without scrolling at 1366×657, 1440×789 and 1920×969
viewports, in all-India and zoomed views. Check this in review for every change to the home page.

Data: `/graphs/card/all/` already returns per city `slum_count`, `total_slum_count`, `household_count__sum`,
`slum_population__sum`, `count_of_toilets_completed__sum`, `city_id`. Add to it (backend change, separate task):
`state` (clean value), `work_type` (`slum` | `city_wide`), `lat`, `lon` (centre of `City.shape`), and a household
count for the cities it leaves out today (Mohanlalganj City, Banthara Town, RamSanehi Ghat, Ichalkaranji; counted from
`graphs.HouseholdData`). Until then,
`app.geo.js` holds a fixed city → state / work type / position table.

### 4.2 `views/cityMap/` — the city map page (`/city/:cityName`)

| File | What it renders / does |
|---|---|
| `CityMapView.js` | Page: full-window Leaflet map (react-leaflet) under the top bar, the two floating panels and the legend; no page scroll; reads `?aw=&ew=&slum=` so a ward or slum link opens at that level. Layout in [map-and-staff-design.md](map-and-staff-design.md) §1. |
| `MapTopBarView.js` | Logo, breadcrumb (each part goes up a level), one search for slum/ward/city, theme switch, Login. |
| `MapListPanelView.js` | Left panel: at city and ward level the slum list first (search, sort, every slum), with a **More** drop-down at the bottom for wards, map key and filters; at slum level two tabs, Map layers and Slums nearby. |
| `MapLayersView.js` | Layer groups as checkboxes with a colour square and count; "Find a layer or house number". |
| `MapStatsPanelView.js` | Right panel: `AreaSummaryView` at city/ward level, `SlumSummaryView` at slum level. |
| `SlumSummaryView.js` | Description, totals, survey dates, stacked bars (occupancy, toilets, type of house), key numbers vs the electoral ward, compare link, View factsheet / Download. |
| `MapLegendView.js` | Small legend for what is drawn at the current level. |
| `CityMapContext.js` | Current level, selected ward/slum ids, panel mode. |
| `CityMapService.js` | `getCity`, `getWardShapes`, `getSlumPanel` (`/component/get_component/<id>?geom=panel`), `getAreaSummary` (`/component/area-summary/?level=&id=`). |
| `AreaSummaryView.js` | Header, totals grid, date rows, What stands out, Where to act first, Key numbers, By topic, footer. |
| `AreaSummaryRankView.js` | Ranking list with measure dropdown. |
| `KeyNumbersView.js` | Key numbers table (here vs parent). |
| `TopicListView.js` | Collapsible topic rows. |
| `SlumLayerListView.js` | Today's slum layer accordion (F/C/S types, child counts). |
| `SlumSurveyLineView.js` | "Survey data: collected …" line under the slum description + "How this slum compares" link. |
| `SlumCompareModalView.js` | reactstrap `Modal` with the compare table (same look as today's tabular-data pop-up). |
| `SlumListView.js` | Slum table under the map (react-data-table-component), with a search that moves the map. |

The rules for what is shown (measures, thresholds, dates, wording) are in `area-summary-design.md` and do not change.

Shared pieces for this page, in `layouts/components/` and `utility/hooks/`:
- `FloatingPanel` (header with title, Swap sides and Hide buttons; body scrolls inside) and `BottomSheet` (phone).
- `usePanelSide` — which side the list and analysis panels sit on; remembered in localStorage per visitor.
- `useMapLevel` — current level and ids from the URL; fires the zoom and loads the panels.
- Map styles in `app.geo.js` (`mapStyles`): ward line, slum with/without survey, slum boundary, occupancy colours,
  from the palette, so the map never uses the old bright reds and greens.

### 4.3 Staff pages (after login)

Staff pages stay in Django in this plan. The shell from `feature/home-insights` (icon menu, floating top bar,
title and breadcrumb row, staff home with bands of cards) is kept as it is. Only its colours change, to the option
chosen in [map-and-staff-design.md](map-and-staff-design.md) §2.2 (recommended F: graphite menu, Shelter blue for the current
page and the main button, yellow marker, blue and yellow in charts; grey dark mode), with the same Light | Dark switch as the public pages (`data-theme` on `<html>`). If the staff
home moves to React later, it becomes `views/staffHome/` under a `StaffLayout` with the same menu config in
`navigation/staff.js` and a login guard in `Router.js`.

---

## 5. Routes and URLs

`router/UIPaths.js`:

```js
const UIPaths = {
  home: "/",
  city: { map: "/city/:cityName" },
  login: "/accounts/login/", // Django page, full reload
  notFound: "/not-found",
  // PLOP: UI PATHS
};
export default UIPaths;
```

`router/routes/PublicRoute.js`:

```js
const PublicRoute = [
  {
    path: UIPaths.home,
    component: lazy(() => import("../../views/home/HomeView")),
    layout: "PublicLayout",
    meta: { publicRoute: true, contentWidth: "full" },
    exact: true,
  },
  {
    path: UIPaths.city.map,
    component: lazy(() => import("../../views/cityMap/CityMapView")),
    layout: "PublicLayout",
    meta: { publicRoute: true, contentWidth: "full" },
    exact: true,
  },
  // PLOP: ROUTES
];
export default PublicRoute;
```

Old links: nginx (or Django) redirects `/city::<name>` → `/city/<name>` with a 301. All v1 routes are public; the
route object keeps `meta.publicRoute` so a later staff route can add a guard in `Router.js` without changing others.

---

## 6. Constants, messages, formatting

`app-utils/app.constants.js` exports one default object, camelCase keys:

```js
const appConstants = {
  wsBaseUrl: process.env.REACT_APP_API_BASE_URL,
  wsPaths: {
    home: { cityCards: "/graphs/card/all/" },
    cityMap: {
      slumPanel: "/component/get_component/:slumID?geom=panel",
      areaSummary: "/component/area-summary/",
    },
    // PLOP: API URLS
  },
  states: { mh: "Maharashtra", up: "Uttar Pradesh", tn: "Tamil Nadu" },
  workType: { slum: "slum", cityWide: "city_wide" },
  areaLevel: { city: "city", adminWard: "aw", electoralWard: "ew", slum: "slum" },
  thresholds: { oldYears: 5, minAnswered: 0.5, standsOut: 1.5, minAffected: 50 },
  cardGrid: { minCard: 175, minCardPhone: 150, maxCard: 320, gap: 10 },
  localStorageKey: { skin: "skn", language: "lng" },
  toastMessage: { errorTimeout: 5000 },
};
export default appConstants;
```

- Every URL in `UIPaths`; every API path in `appConstants.wsPaths` (`:param` placeholders filled with `.replace()`);
  every id, enum and threshold in `appConstants`.
- `app-utils/app.messages.js`: flat snake_case keys, each error with a `<key>_toast_heading`; `$0`/`$1` placeholders,
  read with `appUtils.getAppMessage(key, [args])`. User-visible page text goes in `assets/data/locales/<lang>.json`
  (dot-namespaced keys, `<FormattedMessage id=…/>`), so Marathi and Hindi only need a new file.
- `app.formatter.js`: `formatIndianNumber` (1,11,906), `formatPercent` ("<1%" below 1%), `formatSurveyAge`
  ("mostly in 2016 (10 years ago)"), `formatDate` (17 Nov 2026).

---

## 7. Data flow

- One HTTP entry point: `appUtils.callWebService(options, successCB, errorCB)` (axios). Default method GET for this
  app (public reads). It unwraps `response.data`, normalises errors to
  `{ isSuccess: false, responseMessage: "common_unhandled_exception" }`, and never adds credentials to public calls.
- One service factory per feature, exported already invoked:

```js
// ------------------------------------------------------------------------------------------------------------------------------------
/**
 * Loads the city cards for the home page.
 * @param {*} successCB - called with the response
 * @param {*} errorCB - called with a normalised error
 */
const HomeService = () => {
  const service = {};
  service.getCityCards = (successCB, errorCB) => {
    const options = { method: "GET", url: appConstants.wsBaseUrl + appConstants.wsPaths.home.cityCards };
    appUtils.callWebService(options, successCB, errorCB);
  };
  return service;
};
export default HomeService();
```

- In views: `getXxx` calls the service with nested `xxxSuccessCB` / `xxxErrorCB`; the error callback shows a toast
  (`ToastMessage`) with `getAppMessage(code + "_toast_heading")`.
- Page data lives in local `useState` and the feature's Context. Redux holds only skin and language.
- Loading: `react-loading-skeleton` shaped like the final cards (no layout jump); errors: `AppNoDataFound` with a
  retry button.
- Django responses keep their current shape. Adapting is done in the service, not in the backend.

---

## 8. Coding standard

Prettier (`.prettierrc.js`): `printWidth: 140`, `tabWidth: 2`, `semi: true`, `singleQuote: false`,
`jsxSingleQuote: false`, `trailingComma: "es5"`, `bracketSameLine: true`, `arrowParens: "always"`, `endOfLine: "lf"`.

ESLint (`eslint.config.js`, flat config): `react/function-component-definition` (arrow functions),
`func-style: expression`, `camelcase` (properties: never), `react/jsx-pascal-case`, `import/no-anonymous-default-export`,
`no-duplicate-imports`, `import/order` (builtin, external, internal, parent, sibling, index; blank line between groups),
`unused-imports/no-unused-imports: error`, `react-hooks/rules-of-hooks: error`, `react/react-in-jsx-scope: off`,
`no-undef: error`. `@core` is linted too (it is ours).

Conventions:
- Components are arrow functions with destructured props and defaults; `export default Xxx` at the bottom.
  No PropTypes, no TypeScript in v1.
- Import blocks with headers: `// ** React Imports`, `// ** Third Party Components`, `// ** Styles`, `// ** App Imports`,
  then local files.
- Function separator: a 130-dash comment line, then a JSDoc block (`@param {*} x - meaning`). JSX sections:
  `{/* ---- Map - start ---- */}`.
- Names: handlers `onXxxChange` / `onXxxClick`, loaders `getXxx` / `populateXxx`, callbacks `xxxSuccessCB` /
  `xxxErrorCB`, element ids `txtXxx`, `btnXxx`. No leading underscores on names or files (project rule).
- Every page: `<Helmet><title>{appUtils.getPageTitle(...)}</title></Helmet>`, then the page content.
- Styles: Bootstrap 4 utility classes first; theme colours only from SCSS variables (`_variables.scss`) and CSS custom
  properties for the two skins; no colour literals in components.
- Icons: react-feather; work-type icons from `WorkTypeIcon`.

Theme (`configs/themeConfig.js` + `useSkin`): `layout.skin` is `light` by default; `dark` applies the grey skin
(`body.dark-layout`). The header's Light | Dark switch dispatches `handleSkin`; the choice is kept in localStorage.
Palette (from `home-and-map-improvements.md` §1.2): soft and plain, no black, no pure white, no pill shapes. Light: page
`#e9ece8`, cards `#f6f7f4`, text `#353b37`, buttons `#e2e6df`; secondary blue `#34429a` and yellow `#e8b923`. Dark: page
`#202020`, cards `#2a2a2a`, text `#ededed`, blue `#8a92d4`, yellow `#e9bd16`. Filters are underlined tabs, not chips.

Code generation (`yarn generate`), plop templates:
- `page` — `views/<camel>/<Pascal>View.js`, `<Pascal>Context.js`, `<Pascal>Service.js`; adds the route before
  `// PLOP: ROUTES`, the path before `// PLOP: UI PATHS` and an API stub before `// PLOP: API URLS`.
- `card` — `<Pascal>CardView.js` using reactstrap `Card` and `CardGrid`.
- `service` — a service factory with JSDoc'd `getXxx` methods.
Name prompts accept PascalCase only.

Git hooks: `.husky/pre-commit` runs `yarn lint-staged` (eslint --fix, prettier --write on staged `*.js, *.jsx`).

---

## 9. Security (VAPT rules carried over)

- CSP: the built `index.html` has no inline script; Webpack's runtime chunk is emitted as a file
  (`INLINE_RUNTIME_CHUNK=false`). Hosts used by the app (API origin, map tile host) go in nginx's CSP header,
  matching `CSP_POLICY` in `settings.py`.
- React escapes text by default; no `dangerouslySetInnerHTML` except the India SVG, which is a static file we ship.
- No secrets in `REACT_APP_*` or in the bundle. `.env.*` files are gitignored; `.env.example` lists names only.
- Public endpoints only. The app never calls mastersheet or login-only endpoints. The known gap in
  `component/views.py` (login-only household layers served to anonymous visitors) must be fixed before the city map
  moves to React, because the new panel would display whatever the endpoint returns.
- secure-ls holds only viewer preferences (skin, language), never tokens.

---

## 10. Build and deploy

- `yarn build:<stage>` → `build/`; nginx serves it at `/` with `try_files $uri /index.html` for the public routes,
  and proxies `/graphs/`, `/component/`, `/accounts/`, `/admin/`, `/static/`, `/media/` and the staff pages to Django.
- Phase-in: during phase 1 only `/` is served by React; `/city::<name>` stays on Django until phase 2.
- CI: `yarn lint`, `yarn test`, `yarn build` on every pull request.

---

## 11. Where we improve on the usual setup

Decide these before the first commit; each is cheap now and expensive later.

| Topic | Plan default | Recommendation |
|---|---|---|
| Tests | `react-app-rewired test` with React Testing Library | Keep the script enabled; a smoke test per view and unit tests for `useCardGrid`, `app.formatter`, `app.geo`. |
| axios 0.21.1 | listed | Use the current 1.x: 0.21 has known security advisories. The wrapper hides the change. |
| React 17 / CRA 5 | listed | Fine for v1 and matches the structure. Plan a move to React 18 (`createRoot`) once the app is live. |
| react-hook-form 6 | listed | Only small forms here; v7 is a small change if we start with it. |
| Lint scope | lint `src` | Lint all of `src` including `@core`; lint-staged keeps commits clean. |
| i18n | `en` + `mr` + `hi` from day one | All page text through `FormattedMessage`, none hardcoded. |
| Accessibility | — | Keyboard on map states and tabs, visible focus, alt text, contrast checked in both skins. |

---

## 12. Phases

| Phase | Delivers | Done when |
|---|---|---|
| 0. Setup | Repo, tooling, `@core`, layouts, theme (light + grey dark), i18n, plop templates, CI | `yarn generate page` produces a page that lints, builds and renders. |
| 1. Home page | §4.1 with the India map, cards, filters, zoom | Matches the mockups at the three screen sizes and on a phone; no scrolling at 1366×657. |
| 2. City map (parity) | §4.2 without the summaries: full-window map, levels, both panels (list and layers), swap, phone sheet | Same numbers as the Django page for Thane and Pune slum panels. |
| 3. Ward summaries | Area summary, slum survey line, compare pop-up (needs the backend job and endpoint) | As in `area-summary-design.md`. |
| 4. Map improvements | Phone layout, shareable level links, slum search, survey-age shading | `home-and-map-improvements.md` §2. |
| 5. Retire templates | Remove `slummapdisplay.html` and the public parts of `city_wise_map.html` | Old links redirect; no public page served by Django templates. |

---

## 13. Open questions

1. Separate repository (`shelter-ui`) or a folder in this repo? (Plan assumes separate, same CI.)
2. axios 1.x and react-hook-form 7 from the start (§11)?
3. Map tile provider for the city map in React (today's satellite imagery source and its terms).
4. Who maintains `mr.json` / `hi.json` translations?
