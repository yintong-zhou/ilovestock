# Brand Guidelines — iLoveStock

> Generated with Brand Spec Sheet on 10/20/2026.

## The project

- **Name**: iLoveStock
- **Description**: An educational tool for screening US stocks and reading fundamental and technical analysis
- **Target audience**: People aged 18–50 who are interested in stock investing
- **Sector**: Finance
- **Mood**: Trustworthy

## Colors

### Brand palette

| Role | Hex |
|---|---|
| Primary | `#0B3D62` |
| Secondary | `#1F6F8B` |
| Accent | `#2E9E5B` |
| Dark neutral | `#16232E` |
| Light neutral | `#EEF3F6` |

### Web app palette

Use graphite surfaces for the workspace. Reserve the cyan tint for primary actions, links, keyboard focus, active navigation, and chart highlights. The brand navy works as a supporting color, including the base interval on the iGrowth+ price chart.

| Role | Token | Hex |
|---|---|---|
| Page background | `canvas` | `#111519` |
| Panels | `panel` | `#191E24` |
| Sidebar, inputs and insets | `well` | `#13181D` |
| Borders and chart gridlines | `line` | `#303943` |
| Selected and hover surfaces | `surface-hover` | `#232B33` |
| Interactive accent | `teal-tint` | `#8ED3E7` |
| Primary text | `text` | `#EEF3F6` |
| Secondary text | `secondary` | `#C4CDD5` |
| Muted text | `muted` | `#A0ADB9` |
| Pass and BUY | `pass` | `#75C697` |
| Fail and errors | `fail` | `#EF9A92` |
| N/D, incomplete BUY and warnings | `nd` | `#E2BC73` |

Use short text labels with semantic colors. Keep NO-BUY neutral and use its text to distinguish it. The web tokens are defined in [web/src/index.css](web/src/index.css).

## Typography

- **Headings**: Merriweather, weight 700
- **Body**: Source Sans 3, weight 400
- Use Source Sans 3 at weight 600 for controls, panel headings and emphasis. Use tabular numerals for prices, counts and table values.
- Keep body copy around 60–70 characters per line for readability.

## Tone of voice

`transparent` · `steady` · `consistent` · `reassuring` · `competent`

Use sentence case and name the action directly, for example **Analyze**, **Search**, or **Clear filters**. Keep `BUY`, `BUY*`, and `NO-BUY` for verdicts and `PASS`, `FAIL`, and `N/D` for criteria.

## Imagery & iconography

Real people in professional settings, data and charts presented clearly, consistent line iconography. Avoid ambiguous imagery or anything that manufactures urgency. Use real (anonymized) data patterns in charts rather than generic upward-trending mockups.

The app's navigation uses 18px line icons with a 1.5px stroke. Keep the icon and label aligned and use the cyan indicator for the active page. Provide visible keyboard focus on links, buttons and inputs.

## Spacing & grid

- Use a 4px grid for the app, with 8px between closely related elements and 16px or 24px of panel padding. Page gutters range from 16px to 48px.
- Use a 4px radius for controls and a 6px radius for panels. Use thin borders to separate surfaces, table rows and sections.
- The desktop sidebar is 240px wide. **Settings** sits just above **Lock** at the bottom. Below 1024px, use the full-width top bar with the two actions side by side and keep the active page visible in the scrollable second row.
- Group **Strategy**, **Entry point**, and **Growth basis** in the run form for iGrowth Picking. Use the same select styling in Analysis and Screener.
- In **Logs**, place search and filters above the entries and pagination below them. On narrow panels, logs and stock results reflow into stacked rows. Comparison tables that need their columns stay scrollable within the panel.

## Data visualization and motion

- Use the dashboard's ranked bars to show the criteria that blocked a BUY. Keep a shared 0–100% scale across bars, show the ticker count per criterion, and use one highlight for the leading values. Pair recent tickers with their verdict and fundamental and technical criteria matrix.
- In iGrowth+ results, show daily closing prices in cyan, the pivot as a dashed amber line and the base period as a shaded interval. Include price ticks, dates and levels in the chart or its caption. The app uses [Bklit UI Sparkline geometry](web/src/charts/bklitSparkline.ts) for both charts.
- Use Motion for React for active navigation, progress updates and chart entrance. The default transition is 220ms with `cubic-bezier(0.16, 1, 0.3, 1)`. Let the final values display immediately when reduced motion is enabled.

## Logo — clear space

Anchor the logo at the top left of its container, including the sidebar, mobile top bar and PIN card. Allow clear space equal to the cap height of the mark.

Files (256 px, cropped to the mark):

- `web/public/logo.png`: transparent background. Web app (sidebar, PIN screen, favicon), README.
- `desktop/logo.png`: the same file, for the desktop app (window and installer icon, first-PIN screen).
- `src/ilovestock/logo.png`: white background. PDF documents (History and Watchlist), top left of every page.

## Do's and Don'ts

**Do:**
- Keep every material consistent
- Present data with clean charts
- Show real outcomes, not projections
- Show fees, risks, and terms with the same visual weight as benefits

**Avoid:**
- Make promises the product doesn't keep
- Hide important terms in fine print
- Use unsubstantiated superlatives
- Use countdowns, alarms, or language that manufactures urgency
