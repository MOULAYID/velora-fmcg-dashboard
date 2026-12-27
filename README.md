# Velora Distribution — FMCG dashboard (Python + SQL only)

![Python](https://img.shields.io/badge/Python-3.9%2B-14532d)
![SQL](https://img.shields.io/badge/SQL-SQLite-2e7d5b)
![Dependencies](https://img.shields.io/badge/dependencies-none-e0c46a)
![Pages](https://img.shields.io/badge/sidebar_pages-13-0d3a31)
![License](https://img.shields.io/badge/license-MIT-blue)

**13-page FMCG route-to-market dashboard. Every sidebar item is a real
page, every figure is a named SQL query, and the whole app is Python
standard library only — no packages, and the app itself uses no JavaScript.**

A multi-page data dashboard inspired by the "Synaptic Analysis" UI/UX
(dark-green sidebar with gold active pill, sage background, cream cards,
hero target ring, KPI sparklines, territory bars, category donut, rep
leaderboard), built with **only Python and SQL** — standard library
(`sqlite3`, `http.server`), zero third-party packages, zero JavaScript.

![Velora Distribution — Overview](velora-overview.png)

**Live demo:** https://moulayid.github.io/velora-fmcg-dashboard/ — try the
territory, category and period filters.

## Topic & dataset

**FMCG route-to-market distribution**: a fictional beverage & snacks
distributor ("Velora") selling 48 SKUs in 6 categories to 630 outlets
(supermarkets, convenience stores, cafés, bakeries, restaurants) across
6 French regions (Île-de-France, Auvergne-Rhône-Alpes,
Provence-Alpes-Côte d'Azur, Occitanie, Hauts-de-France,
Nouvelle-Aquitaine), Jan 2025 – Dec 2026. Amounts in EUR.

Demo data is synthetic but realistic and deterministically seeded:
25,518 orders, 86,187 order lines, 58,032 rep visits, monthly stock
snapshots, market size, targets, campaigns and expenses.

## Sidebar — every item is a real page

| Page | What it shows |
|---|---|
| Home | Company summary + links to every section |
| Overview | Target ring, KPIs, monthly sales vs last year/target, territory bars, category donut, rep leaderboard |
| Sales | Orders, channels, discounts, returns, top SKUs |
| Territories | Regions vs target, growth, share, outlets, visit coverage |
| Team | 24 reps: attainment, visit completion, order conversion |
| Products | Category performance, sales mix, top products & margin |
| Market | Market size, share trend, share by category |
| Customers | Outlets by type/segment, active & at-risk accounts, top customers |
| Visits | Planned vs completed route visits, conversion, by territory/rep |
| Stock | Warehouse stock value, low/excess/expiry alerts |
| Finance | P&L, gross/net margin, opex breakdown, P&L by territory |
| Marketing | Campaign spend, attributed sales, ROI |
| Plan | Attainment & gaps by territory/category/rep, next-month forecast |

Filters (territory, category where relevant, Month / 3 months /
Year to date / 12 months) re-run the SQL server-side.

## Architecture

- `schema.sql` — relational schema: 7 dimensions
  (territory, category, product, rep, customer, warehouse) + facts
  (orders, order lines, visits, stock, market, targets, rep targets,
  campaigns, expenses).
- `queries.sql` — every figure on every page is a named SQL query
  (CTEs, conditional aggregation, YoY windows, joins across facts).
- `app.py` — seeds the SQLite database on first run (`velora.db`),
  renders pages and SVG charts from SQL result sets, serves them.
- `docs/` — static HTML snapshot of all 13 pages for GitHub Pages.
  Every territory × category × period combination is pre-rendered by the
  same SQL-backed `render()` and embedded (gzip) in each page, so the
  filters work on a static host with no backend.

## Run

```bash
python3 app.py             # http://localhost:8000
python3 app.py --check     # render all 13 pages + verify sidebar links
python3 app.py --snapshot  # regenerate docs/*.html
python3 app.py --rebuild   # rebuild the demo database from scratch
```

Requires Python 3.9+. Nothing to install. On Windows, use `py app.py`
instead of `python3 app.py`. The demo database (`velora.db`) is built
automatically on first run and is not committed.
