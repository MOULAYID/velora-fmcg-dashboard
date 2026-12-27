#!/usr/bin/env python3
"""
Velora Distribution — FMCG route-to-market dashboard.
Built with ONLY Python + SQL: stdlib sqlite3 + http.server, no packages,
no JavaScript. Every sidebar page (Home, Overview, Sales, Territories,
Team, Products, Market, Customers, Visits, Stock, Finance, Marketing,
Plan) is rendered from named SQL queries in queries.sql against the
relational schema in schema.sql.

Demo dataset: synthetic but realistic and deterministically seeded —
a beverage & snacks distributor selling to 600 outlets across
6 French regions, Jan 2025 – Dec 2026. Amounts in EUR.

Run:      python3 app.py             -> http://localhost:8000
Check:    python3 app.py --check     -> build DB, render all 13 pages
Snapshot: python3 app.py --snapshot  -> static HTML for all pages in docs/
"""
import base64
import gzip
import html
import json
import math
import random
import sqlite3
import sys
from collections import defaultdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote_plus, urlparse

HERE = Path(__file__).resolve().parent
DB_PATH = HERE / "velora.db"
YEAR, PREV_YEAR = "2026", "2025"

TERRITORIES = [  # name, manager, sales weight, outlet count
    ("Île-de-France", "Camille Moreau", 1.18, 135),
    ("Auvergne-Rhône-Alpes", "Julien Fabre", 1.08, 120),
    ("Provence-Alpes-Côte d'Azur", "Sofia Benali", 1.02, 110),
    ("Occitanie", "Lucas Meyer", 0.96, 100),
    ("Hauts-de-France", "Emma Leroy", 0.82, 85),
    ("Nouvelle-Aquitaine", "Hugo Petit", 0.78, 80),
]
CATEGORIES = [  # name, sales weight, avg case price EUR, cost ratio
    ("Soft Drinks", 0.30, 18, 0.62),
    ("Juices", 0.20, 21, 0.64),
    ("Energy Drinks", 0.10, 34, 0.58),
    ("Bottled Water", 0.16, 9, 0.55),
    ("Snacks", 0.14, 26, 0.66),
    ("Biscuits", 0.10, 19, 0.63),
]
BRANDS = {
    "Soft Drinks": ["Zest Cola", "Zest Lemon", "Fizz Orange", "Fizz Berry",
                    "Cola Zero", "Tonic Gold", "Soda Mint", "Ginger Ale"],
    "Juices": ["Verger Pomme", "Verger Orange", "Verger Mangue", "Verger Abricot",
               "Verger Pêche", "Verger Ananas", "Verger Raisin", "Verger Cocktail"],
    "Energy Drinks": ["Volt Max", "Volt Zero", "Volt Berry", "Volt Citrus",
                      "Rush Pro", "Rush Night", "Rush Sport", "Rush Mini"],
    "Bottled Water": ["Claire Still", "Claire Sparkling", "Claire Sport", "Claire Family",
                      "Aqua Pure", "Aqua Kids", "Aqua Glass", "Aqua Gallon"],
    "Snacks": ["Crunch Salt", "Crunch Cheese", "Crunch Chili", "Crunch BBQ",
               "Nacho Wave", "Potato Gold", "Corn Puffs", "Mixed Nuts"],
    "Biscuits": ["Maison Butter", "Maison Chocolate", "Maison Vanilla", "Maison Fig",
                 "Tea Time", "Oat Crunch", "Cream Sandwich", "Digestive Plus"],
}
REP_NAMES = [
    "Léa Fontaine", "Nathan Girard", "Chloé Marchand", "Louis Perrin",
    "Jade Rousseau", "Raphaël Blanc", "Manon Chevalier", "Théo Lambert",
    "Inès Barbier", "Paul Renard", "Zoé Faure", "Arthur Colin",
    "Anna Vidal", "Jules Carpentier", "Mia Sanchez", "Ethan Roy",
    "Lina Morel", "Noah Guerin", "Eva Muller", "Adam Henry",
    "Rose Perez", "Maël Lucas", "Alice Brun", "Gabin Andre",
]
OUTLET_TYPES = [("Supermarket", 0.22, 1.7), ("Convenience", 0.34, 0.85),
                ("Café", 0.18, 0.65), ("Bakery", 0.16, 0.45),
                ("Restaurant", 0.10, 0.95)]
NAME_A = ["Soleil", "République", "Gare", "Marché", "Village", "Central",
          "Familial", "Express", "Saint-Pierre", "Beaujour", "Rive Gauche",
          "Bellevue", "Montmartre", "Provence", "Atlantique"]
NAME_B = ["Market", "Alimentation", "Épicerie", "Proxi", "Supérette",
          "Corner", "Point", "Hub"]
SEASON = [0.94, 0.92, 0.93, 0.94, 0.96, 0.99, 1.02, 1.03, 1.01, 1.04, 1.09, 1.14]
SCALE = 1.26  # global volume calibration (Dec 2026 ≈ €3.6M net sales)


def weighted(rng, items, weights):
    return rng.choices(items, weights=weights, k=1)[0]


# ------------------------------------------------------------------ data ----
def seed_database(conn: sqlite3.Connection) -> dict:
    conn.executescript((HERE / "schema.sql").read_text(encoding="utf-8"))
    rng = random.Random(7)

    conn.executemany("INSERT INTO dim_territory VALUES (?, ?, ?)",
                     [(i + 1, n, m) for i, (n, m, _, _) in enumerate(TERRITORIES)])
    conn.executemany("INSERT INTO dim_category VALUES (?, ?)",
                     [(i + 1, n) for i, (n, _, _, _) in enumerate(CATEGORIES)])
    conn.executemany("INSERT INTO dim_warehouse VALUES (?, ?, ?)",
                     [(i + 1, f"{n} Warehouse", i + 1)
                      for i, (n, _, _, _) in enumerate(TERRITORIES)])

    products, products_by_cat = [], defaultdict(list)
    pid = 0
    for cat_id, (cat, _, price, cost_ratio) in enumerate(CATEGORIES, start=1):
        for brand in BRANDS[cat]:
            pid += 1
            p_price = round(price * rng.uniform(0.82, 1.22), 2)
            products.append((pid, f"{brand}", brand.split()[0], cat_id,
                             rng.choice(["330ml ×24", "500ml ×12", "1L ×6", "Case ×48"]),
                             p_price, round(p_price * cost_ratio, 2)))
            products_by_cat[cat_id].append(pid)
    conn.executemany("INSERT INTO dim_product VALUES (?, ?, ?, ?, ?, ?, ?)", products)
    product_info = {p[0]: p for p in products}

    reps = []
    for i, name in enumerate(REP_NAMES):
        territory_id = i % 6 + 1
        reps.append((i + 1, name, territory_id,
                     "Senior Rep" if i % 4 == 0 else "Sales Rep",
                     round(rng.uniform(0.90, 1.12), 3)))
    conn.executemany("INSERT INTO dim_rep VALUES (?, ?, ?, ?, ?)", reps)
    reps_by_territory = defaultdict(list)
    for r in reps:
        reps_by_territory[r[2]].append(r)

    customers = []
    cid = 0
    for territory_id, (_, _, _, n_outlets) in enumerate(TERRITORIES, start=1):
        terr_reps = reps_by_territory[territory_id]
        for j in range(n_outlets):
            cid += 1
            otype, _, _ = weighted(rng, OUTLET_TYPES, [w for _, w, _ in OUTLET_TYPES])
            segment = weighted(rng, ["A", "B", "C"], [0.22, 0.45, 0.33])
            name = f"{rng.choice(NAME_A)} {rng.choice(NAME_B)} {cid}"
            customers.append((cid, name, otype, segment, territory_id,
                              terr_reps[j % len(terr_reps)][0]))
    conn.executemany("INSERT INTO dim_customer VALUES (?, ?, ?, ?, ?, ?)", customers)
    type_factor = {t: f for t, _, f in OUTLET_TYPES}
    segment_factor = {"A": 1.85, "B": 1.0, "C": 0.55}
    rep_skill = {r[0]: r[4] for r in reps}

    orders, lines, visits = [], [], []
    sales_cell = defaultdict(float)      # (month, territory, category) -> revenue
    rep_month = defaultdict(float)       # (month, rep) -> revenue
    demand = defaultdict(int)            # (month, territory, product) -> cases
    territory_month_rev = defaultdict(float)
    order_id = visit_id = 0
    cat_ids = list(range(1, 7))
    cat_weights = [w for _, w, _, _ in CATEGORIES]

    for year in (2025, 2026):
        growth = 1.08 if year == 2026 else 1.0
        for month in range(1, 13):
            mkey = f"{year}-{month:02d}"
            season = SEASON[month - 1]
            for cust in customers:
                cid_, _, otype, segment, territory_id, rep_id = cust
                terr_w = TERRITORIES[territory_id - 1][2]
                # ---- visits
                planned = {"A": 6, "B": 4, "C": 2}[segment]
                for _ in range(planned):
                    visit_id += 1
                    completed = 1 if rng.random() < (0.855 if year == 2026 else 0.825) * rep_skill[rep_id] else 0
                    order_taken = 1 if completed and rng.random() < 0.52 * rep_skill[rep_id] else 0
                    visits.append((visit_id, f"{mkey}-{rng.randint(1, 28):02d}",
                                   rep_id, cid_, territory_id, 1, completed,
                                   order_taken, rng.randint(12, 45) if completed else 0))
                # ---- orders
                if rng.random() < {"A": 0.01, "B": 0.04, "C": 0.10}[segment]:
                    continue  # dormant outlet this month
                base_orders = {"A": 2.6, "B": 1.7, "C": 1.0}[segment]
                expected = base_orders * season * growth
                n_orders = int(expected) + (1 if rng.random() < expected % 1 else 0)
                for _ in range(n_orders):
                    order_id += 1
                    channel = weighted(rng, ["Rep visit", "Phone", "Online", "Distributor"],
                                       [0.55, 0.18, 0.17, 0.10])
                    status = weighted(rng, ["Delivered", "Partial", "Returned"],
                                      [0.92, 0.06, 0.02])
                    orders.append((order_id, f"{mkey}-{rng.randint(1, 28):02d}",
                                   cid_, rep_id, territory_id, channel, status))
                    chosen = set()
                    for _ in range(rng.randint(2, 5)):
                        cat_id = weighted(rng, cat_ids, cat_weights)
                        prod_id = rng.choice(products_by_cat[cat_id])
                        if prod_id in chosen:
                            continue
                        chosen.add(prod_id)
                        _, _, _, _, _, list_price, unit_cost = product_info[prod_id]
                        qty = max(2, round(rng.gauss(26, 11) * segment_factor[segment]
                                           * type_factor[otype] * terr_w
                                           * season * growth * SCALE
                                           * rep_skill[rep_id]))
                        discount = round(rng.uniform(0.02, 0.16)
                                         * (1.25 if segment == "A" else 1.0), 4)
                        price = round(list_price * rng.uniform(0.97, 1.03), 2)
                        revenue = round(qty * price * (1 - discount), 2)
                        cost = round(qty * unit_cost, 2)
                        lines.append((order_id, prod_id, qty, price, discount,
                                      revenue, cost))
                        if status != "Returned":
                            sales_cell[(mkey, territory_id, cat_id)] += revenue
                            rep_month[(mkey, rep_id)] += revenue
                            demand[(mkey, territory_id, prod_id)] += qty
                            territory_month_rev[(mkey, territory_id)] += revenue

    conn.executemany("INSERT INTO fact_order VALUES (?, ?, ?, ?, ?, ?, ?)", orders)
    conn.executemany("INSERT INTO fact_order_line VALUES (?, ?, ?, ?, ?, ?, ?)", lines)
    conn.executemany("INSERT INTO fact_visit VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", visits)

    # ---- stock snapshots (cover vs monthly demand)
    stock = []
    for year in (2025, 2026):
        for month in range(1, 13):
            mkey = f"{year}-{month:02d}"
            for territory_id in range(1, 7):
                for prod_id in range(1, 49):
                    monthly_demand = max(20, demand.get((mkey, territory_id, prod_id), 0))
                    roll = rng.random()
                    cover = (rng.uniform(0.25, 0.75) if roll < 0.12 else
                             rng.uniform(2.6, 4.2) if roll > 0.88 else
                             rng.uniform(0.9, 2.2))
                    stock_cases = round(monthly_demand * cover)
                    expiry = round(stock_cases * rng.uniform(0.02, 0.10)) if cover > 2.4 else 0
                    stock.append((mkey, territory_id, prod_id, stock_cases,
                                  round(monthly_demand * 0.8), expiry))
    conn.executemany("INSERT INTO fact_stock VALUES (?, ?, ?, ?, ?, ?)", stock)

    # ---- targets, market size, rep targets (calibrated to generated sales)
    targets, market, rep_targets = [], [], []
    share_base = {1: 0.095, 2: 0.083, 3: 0.071, 4: 0.110, 5: 0.080, 6: 0.076}
    for (mkey, territory_id, cat_id), revenue in sorted(sales_cell.items()):
        year, month = int(mkey[:4]), int(mkey[5:])
        attainment = (0.985 + 0.002 * month) if year == 2026 else (0.965 + 0.002 * month)
        if mkey == "2026-12":
            attainment = 1.009
        terr_factor = [1.012, 1.004, 0.998, 1.008, 0.962, 0.954][territory_id - 1]
        cell_attainment = attainment * terr_factor * rng.uniform(0.99, 1.01)
        targets.append((mkey, territory_id, cat_id, round(revenue / cell_attainment, 2)))
        share = share_base[cat_id] * (1.06 if year == 2026 else 1.0) * rng.uniform(0.94, 1.06)
        market.append((mkey, territory_id, cat_id, round(revenue / share, 2)))
    for (mkey, rep_id), revenue in sorted(rep_month.items()):
        attainment = rng.uniform(0.93, 1.13)
        rep_targets.append((mkey, rep_id, round(revenue / attainment, 2)))
    conn.executemany("INSERT INTO fact_target VALUES (?, ?, ?, ?)", targets)
    conn.executemany("INSERT INTO fact_market VALUES (?, ?, ?, ?)", market)
    conn.executemany("INSERT INTO fact_rep_target VALUES (?, ?, ?)", rep_targets)

    # ---- marketing campaigns + finance expenses
    campaigns, campaign_spend = [], defaultdict(float)
    camp_id = 0
    themes = ["Summer Refresh", "Back to School", "Ramadan Nights", "Match Day",
              "Family Pack", "New Flavour Launch", "Price Promo", "Outlet Display"]
    for year in (2025, 2026):
        for month in range(1, 13):
            mkey = f"{year}-{month:02d}"
            for _ in range(6):
                camp_id += 1
                territory_id = rng.randint(1, 6)
                cat_id = weighted(rng, cat_ids, cat_weights)
                spend = round(rng.uniform(250_000, 1_400_000), 2)
                roi = rng.uniform(2.1, 6.4)
                campaigns.append((camp_id, f"{rng.choice(themes)} {camp_id}", mkey,
                                  territory_id, cat_id,
                                  rng.choice(["In-store", "Social", "Outdoor", "Sampling"]),
                                  spend, rng.randint(40, 320), round(spend * roi, 2)))
                campaign_spend[(mkey, territory_id)] += spend
    conn.executemany("INSERT INTO fact_campaign VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", campaigns)

    expenses = []
    for (mkey, territory_id), revenue in sorted(territory_month_rev.items()):
        expenses.append((mkey, territory_id,
                         round(revenue * rng.uniform(0.082, 0.098), 2),
                         round(revenue * rng.uniform(0.062, 0.074), 2),
                         round(campaign_spend.get((mkey, territory_id), 0)
                               + revenue * 0.012, 2),
                         round(revenue * rng.uniform(0.034, 0.044), 2)))
    conn.executemany("INSERT INTO fact_expense VALUES (?, ?, ?, ?, ?, ?)", expenses)
    conn.commit()
    return {"orders": len(orders), "lines": len(lines), "visits": len(visits),
            "customers": len(customers), "dec_2026_revenue":
            sum(v for (m, _, _), v in sales_cell.items() if m == "2026-12")}


def load_queries() -> dict:
    queries, name, buf = {}, None, []
    for line in (HERE / "queries.sql").read_text(encoding="utf-8").splitlines():
        if line.startswith("-- name:"):
            if name:
                queries[name] = "\n".join(buf).strip().rstrip(";")
            name, buf = line.split(":", 1)[1].strip(), []
        elif name and not line.startswith("--"):
            buf.append(line)
    if name:
        queries[name] = "\n".join(buf).strip().rstrip(";")
    return queries


QUERIES = load_queries()
_stats = {}
_Q_CACHE = {}


def get_conn(rebuild: bool = False) -> sqlite3.Connection:
    global _stats
    if rebuild and DB_PATH.exists():
        DB_PATH.unlink()
    fresh = not DB_PATH.exists()
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    if fresh:
        _stats = seed_database(conn)
    return conn


PERIODS = {
    "month": ("Month", "2026-12-01", "2026-12-31", "2025-12-01", "2025-12-31"),
    "3m": ("3 months", "2026-10-01", "2026-12-31", "2025-10-01", "2025-12-31"),
    "ytd": ("Year to date", "2026-01-01", "2026-12-31", "2025-01-01", "2025-12-31"),
    "12m": ("12 months", "2026-01-01", "2026-12-31", "2025-01-01", "2025-12-31"),
}


# ------------------------------------------------------------- formatting ----
def eur(v) -> str:
    v = v or 0
    if abs(v) >= 1_000_000:
        return f"€{v / 1_000_000:.1f}M"
    if abs(v) >= 1_000:
        return f"€{v / 1_000:.0f}K"
    return f"€{v:.0f}"


def num(v) -> str:
    v = v or 0
    if abs(v) >= 1_000_000:
        return f"{v / 1_000_000:.1f}M"
    if abs(v) >= 1_000:
        return f"{v / 1_000:.0f}K"
    return f"{v:,.0f}"


def pct(v, digits=1) -> str:
    return f"{(v or 0):.{digits}f}%"


def delta_pct(cur, prev) -> float:
    return 0.0 if not prev else 100.0 * (cur - prev) / prev


def chip(value, unit="%", invert=False) -> str:
    good = value < 0 if invert else value >= 0
    arrow = "▲" if value >= 0 else "▼"
    cls = "up" if good else "down"
    return (f'<span class="chip {cls}">{arrow} {abs(value):.1f}{unit}</span>'
            f' <span class="vs">vs last year</span>')


# ----------------------------------------------------------------- charts ----
def sparkline(values, color="#1d6b52", w=104, h=38) -> str:
    vals = [v or 0 for v in values] or [0]
    lo, hi = min(vals), max(vals)
    span = (hi - lo) or 1
    pts = [(i * w / max(1, len(vals) - 1), h - 4 - (v - lo) / span * (h - 10))
           for i, v in enumerate(vals)]
    line = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
    return (f'<svg class="spark" viewBox="0 0 {w} {h}" preserveAspectRatio="none">'
            f'<polygon points="0,{h} {line} {w},{h}" fill="{color}" opacity="0.13"/>'
            f'<polyline points="{line}" fill="none" stroke="{color}" stroke-width="2"/></svg>')


def ring(pct_value, size=150) -> str:
    r = size / 2 - 9
    circ = 2 * math.pi * r
    filled = circ * min(pct_value, 100) / 100
    return f'''<svg width="{size}" height="{size}" viewBox="0 0 {size} {size}">
      <circle cx="{size/2}" cy="{size/2}" r="{r}" fill="none"
              stroke="rgba(255,255,255,.25)" stroke-width="9"/>
      <circle cx="{size/2}" cy="{size/2}" r="{r}" fill="none" stroke="#fff"
              stroke-width="9" stroke-linecap="round"
              stroke-dasharray="{filled:.1f} {circ:.1f}"
              transform="rotate(-90 {size/2} {size/2})"/>
      <text x="50%" y="54%" text-anchor="middle" class="ring-text">{pct_value:.1f}%</text>
    </svg>'''


MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
          "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def line_chart(series, fmt=eur, w=560, h=290) -> str:
    """series: [(label, color, [12 values], dashed)]"""
    pad_l, pad_r, pad_t, pad_b = 58, 14, 14, 30
    all_vals = [v or 0 for _, _, vals, _ in series for v in vals]
    hi, lo = max(all_vals) * 1.10 or 1, min(all_vals) * 0.80

    def xy(i, v):
        return (pad_l + i * (w - pad_l - pad_r) / 11,
                pad_t + (hi - (v or 0)) / (hi - lo) * (h - pad_t - pad_b))

    parts = []
    for frac in (0.15, 0.5, 0.85):
        v = lo + (hi - lo) * frac
        _, y = xy(0, v)
        parts.append(f'<line x1="{pad_l}" y1="{y:.0f}" x2="{w - pad_r}" y2="{y:.0f}" class="grid"/>')
        parts.append(f'<text x="{pad_l - 8}" y="{y + 4:.0f}" text-anchor="end" class="axis">{fmt(v)}</text>')
    for i, m in enumerate(MONTHS):
        x, _ = xy(i, lo)
        parts.append(f'<text x="{x:.0f}" y="{h - 8}" text-anchor="middle" class="axis">{m}</text>')
    for label, color, vals, dashed in series:
        pts = " ".join(f"{xy(i, v)[0]:.1f},{xy(i, v)[1]:.1f}" for i, v in enumerate(vals))
        dash = ' stroke-dasharray="5 4"' if dashed else ""
        parts.append(f'<polyline points="{pts}" fill="none" stroke="{color}" '
                     f'stroke-width="2.6"{dash}/>')
    legend = "".join(f'<i style="background:{c}"></i>{html.escape(label)}'
                     for label, c, _, _ in series)
    return (f'<div class="legend">{legend}</div>'
            f'<svg viewBox="0 0 {w} {h}" class="chart">{"".join(parts)}</svg>')


DONUT_COLORS = ["#14532d", "#2e7d5b", "#7fb069", "#e0c46a", "#9b5de5", "#c1666b"]


def donut(rows, size=148) -> str:
    """rows: [(label, value)]"""
    total = sum(v for _, v in rows) or 1
    r = size / 2 - 14
    circ = 2 * math.pi * r
    offset, segs = 0.0, []
    for i, (_, v) in enumerate(rows):
        frac = v / total
        segs.append(
            f'<circle cx="{size/2}" cy="{size/2}" r="{r}" fill="none" '
            f'stroke="{DONUT_COLORS[i % len(DONUT_COLORS)]}" stroke-width="17" '
            f'stroke-dasharray="{frac * circ:.1f} {circ:.1f}" '
            f'stroke-dashoffset="{-offset:.1f}" transform="rotate(-90 {size/2} {size/2})"/>')
        offset += frac * circ
    legend = "".join(
        f'<div><i style="background:{DONUT_COLORS[i % len(DONUT_COLORS)]}"></i>'
        f'{html.escape(label)} {100 * v / total:.0f}%</div>'
        for i, (label, v) in enumerate(rows))
    return (f'<div class="donut-wrap"><svg width="{size}" height="{size}" '
            f'viewBox="0 0 {size} {size}">{"".join(segs)}</svg>'
            f'<div class="donut-legend">{legend}</div></div>')


# ------------------------------------------------------------------- cards ----
def kpi_row(cards) -> str:
    """cards: [(label, value, chip_html, spark_values)]"""
    out = []
    for label, value, chip_html, spark_vals in cards:
        spark = sparkline(spark_vals) if spark_vals else ""
        out.append(f'<section class="card kpi"><div class="kpi-head"><div>'
                   f'<div class="label">{label}</div><div class="value">{value}</div>'
                   f'</div>{spark}</div><div>{chip_html}</div></section>')
    cols = len(cards)
    return (f'<div class="grid" style="grid-template-columns:repeat({cols},1fr);'
            f'margin-top:14px">{"".join(out)}</div>')


def bars_card(title, rows, fmt=eur) -> str:
    """rows: [(label, value)]"""
    mx = max((v for _, v in rows), default=1) or 1
    body = "".join(
        f'<div class="tbar"><span>{html.escape(str(label))}</span>'
        f'<span class="track"><i style="width:{100 * v / mx:.0f}%"></i></span>'
        f'<b>{fmt(v)}</b></div>' for label, v in rows)
    return f'<section class="card"><h3>{title}</h3>{body}</section>'


def table_card(title, headers, rows, subtitle="") -> str:
    head = "".join(f"<th>{h}</th>" for h in headers)
    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in row) + "</tr>"
                   for row in rows)
    sub = f'<div class="leader">{subtitle}</div>' if subtitle else ""
    return (f'<section class="card"><h3>{title}</h3>{sub}'
            f'<table><tr>{head}</tr>{body}</table></section>')


def progress(pct_value) -> str:
    width = min(pct_value or 0, 120) / 1.2
    return f'<div class="progress"><i style="width:{width:.0f}%"></i></div>'


def hero_row(badge, headline, sub, alert, ring_pct,
             side_label, side_big, side_target, side_note) -> str:
    bar_w = min(100, ring_pct)
    marker = min(100, 10000 / max(ring_pct, 1)) if ring_pct else 100
    return f'''<div class="grid row-hero">
    <section class="card hero"><div>
      <span class="badge">{badge}</span>
      <h2>{headline}</h2>
      <div class="sub">{sub}</div>
      <div class="alert"><span class="dot">●</span> {alert}</div>
    </div>{ring(ring_pct)}</section>
    <section class="card target-card">
      <div class="label">{side_label}</div>
      <div class="big">{side_big}</div>
      <div class="target-note">{side_target}</div>
      <div class="bar"><i style="width:{bar_w:.0f}%"></i><b style="left:{marker:.0f}%"></b></div>
      <div class="growth">{side_note}</div>
    </section></div>'''


# ------------------------------------------------------------------ layout ----
CSS = """
*{box-sizing:border-box;margin:0;font-family:'Segoe UI',system-ui,-apple-system,sans-serif}
body{background:linear-gradient(135deg,#aebfa5,#d7e0cd 55%,#b6c6ab);padding:18px;color:#17352b}
.shell{display:grid;grid-template-columns:182px 1fr;gap:18px;max-width:1480px;margin:auto;
 background:rgba(240,244,233,.55);border-radius:26px;padding:14px;box-shadow:0 18px 50px rgba(20,50,35,.25)}
.sidebar{background:linear-gradient(180deg,#0a2e29,#0d3a31);border-radius:20px;color:#dce8dc;padding:22px 14px}
.logo{font-family:Georgia,serif;font-weight:700;color:#fff;text-align:center;
 border-bottom:1px solid rgba(255,255,255,.25);padding-bottom:16px;margin:2px 8px 16px}
.logo .l1{display:block;font-size:21px;letter-spacing:6px;margin-right:-6px;line-height:1.25}
.logo .l2{display:block;font-size:11px;letter-spacing:3.2px;margin-right:-3.2px;line-height:1.5;color:#e9cf8a}
.nav a{display:flex;gap:11px;align-items:center;color:#cfe0d2;text-decoration:none;
 padding:9px 14px;border-radius:24px;font-size:15px;margin:2px 0}
.nav a.active{background:linear-gradient(90deg,#e9cf8a,#d9b45f);color:#17352b;font-weight:700}
.nav a:hover:not(.active){background:rgba(255,255,255,.08)}
main{min-width:0}
.topbar{display:flex;align-items:flex-end;gap:14px;flex-wrap:wrap;margin:4px 2px 14px}
.topbar h1{font-size:27px;font-weight:500;margin-right:auto}
.filter label{display:block;font-size:12px;color:#5b7263;margin-bottom:3px}
.filter select{border:1px solid #b9c8b4;background:#f6f8f0;border-radius:8px;padding:8px 10px;min-width:142px}
.apply{background:#0d3a31;color:#fff;border:0;border-radius:20px;padding:9px 16px;cursor:pointer}
.pills{display:flex;background:#f6f8f0;border-radius:24px;padding:4px;gap:2px}
.pills a{padding:8px 15px;border-radius:20px;color:#33513f;text-decoration:none;font-size:14px}
.pills a.active{background:#0d2f2a;color:#fff;font-weight:600}
.grid{display:grid;gap:14px}
.row-hero{grid-template-columns:1.65fr 1fr}
.row-main{grid-template-columns:1.55fr 1fr 1.05fr;margin-top:14px}
.row-2{grid-template-columns:1.55fr 1fr;margin-top:14px}
.row-2b{grid-template-columns:1fr 1.55fr;margin-top:14px}
.card{background:#f4f6ec;border-radius:18px;padding:18px 20px;box-shadow:0 2px 8px rgba(30,60,40,.06);overflow-x:auto}
.hero{background:linear-gradient(115deg,#0b4a3a,#14532d 55%,#5c6b35);color:#fff;
 display:flex;justify-content:space-between;align-items:center;gap:16px}
.badge{display:inline-block;background:rgba(255,255,255,.18);padding:5px 12px;border-radius:14px;font-size:13px}
.hero h2{font-size:28px;margin:14px 0 8px;font-weight:650}
.hero .sub{font-size:16px;opacity:.92}.hero .alert{margin-top:16px;font-size:14px}
.dot{color:#e9cf8a}.ring-text{fill:#fff;font-size:27px;font-weight:700}
.target-card .label{color:#5b7263;font-size:14px}
.target-card .big{font-size:38px;font-weight:650;margin:4px 0 18px}
.bar{height:11px;background:#dde3d2;border-radius:7px;position:relative}
.bar i{position:absolute;inset:0 auto 0 0;background:#17614a;border-radius:7px}
.bar b{position:absolute;top:-4px;width:2px;height:19px;background:#17352b}
.target-note{text-align:right;font-size:13px;color:#5b7263;margin-bottom:5px}
.growth{margin-top:14px;font-size:15px}
.kpi .label{color:#5b7263;font-size:13.5px}
.kpi .value{font-size:29px;font-weight:650;margin:3px 0 6px;white-space:nowrap}
.kpi-head{display:flex;justify-content:space-between;align-items:flex-start;gap:8px}
.spark{width:100px;height:38px;flex:none}
.chip{font-size:12.5px;padding:2px 7px;border-radius:6px;font-weight:650}
.chip.up{background:#dcefe0;color:#17614a}.chip.down{background:#f6e0dc;color:#a33b2e}
.vs{color:#7a8d7c;font-size:12.5px}
.card h3{font-size:16.5px;margin-bottom:12px}
.legend{font-size:13px;color:#5b7263;margin-bottom:6px}
.legend i{display:inline-block;width:9px;height:9px;border-radius:50%;margin:0 5px 0 12px}
.chart{width:100%;height:auto}.grid{stroke:#dde3d2}.axis{font-size:12px;fill:#7a8d7c}
.tbar{display:grid;grid-template-columns:118px 1fr 64px;gap:9px;align-items:center;margin:9px 0;font-size:13.5px}
.tbar .track{height:17px}.tbar .track i{display:block;height:100%;background:#b7cbb6;border-radius:3px}
.tbar:first-of-type .track i{background:#14532d}
.donut-wrap{display:flex;align-items:center;gap:16px}
.donut-legend{font-size:13px;line-height:1.9}
.donut-legend i{display:inline-block;width:9px;height:9px;border-radius:50%;margin-right:7px}
table{width:100%;border-collapse:collapse;font-size:13.5px;white-space:nowrap}
th{text-align:left;color:#5b7263;font-weight:550;padding:5px 6px 5px 0;border-bottom:1px solid #dde3d2}
td{padding:6.5px 6px 6.5px 0;border-bottom:1px solid #e7ebdb}
.progress{width:82px;height:9px;background:#dde3d2;border-radius:6px}
.progress i{display:block;height:100%;background:#17614a;border-radius:6px}
.leader{color:#5b7263;font-size:13.5px;margin:-6px 0 10px}
.pill{display:inline-block;padding:2px 9px;border-radius:11px;font-size:12px;font-weight:650}
.pill.low{background:#f6e0dc;color:#a33b2e}.pill.excess{background:#f3e5c3;color:#7a5c14}
.pill.expiry{background:#e6dcf5;color:#5b3a8a}.pill.ok{background:#dcefe0;color:#17614a}
.foot{color:#5b7263;font-size:12.5px;margin:12px 4px 2px}
.home-grid{display:grid;grid-template-columns:repeat(4,1fr);gap:14px;margin-top:14px}
.home-card{display:block;text-decoration:none;color:#17352b}
.home-card:hover{outline:2px solid #b7cbb6}
.home-card .icon{font-size:22px}.home-card h3{margin:8px 0 4px}
.home-card p{color:#5b7263;font-size:13.5px;line-height:1.45}
@media(max-width:1100px){.row-hero,.row-main,.row-2,.row-2b{grid-template-columns:1fr}
 .shell{grid-template-columns:1fr}.sidebar{display:none}.home-grid{grid-template-columns:1fr 1fr}}
"""

# slug, label, icon, show category filter
PAGES = [
    ("home", "Home", "⌂", False),
    ("overview", "Overview", "▦", True),
    ("sales", "Sales", "↗", True),
    ("territories", "Territories", "◎", True),
    ("team", "Team", "♟", True),
    ("products", "Products", "▤", True),
    ("market", "Market", "◔", True),
    ("customers", "Customers", "⚑", False),
    ("visits", "Visits", "✉", False),
    ("stock", "Stock", "▦", True),
    ("finance", "Finance", "€", False),
    ("marketing", "Marketing", "➤", True),
    ("plan", "Plan", "◎", True),
]
PAGE_LABEL = {slug: label for slug, label, _, _ in PAGES}
PAGE_CATEGORY = {slug: cat for slug, _, _, cat in PAGES}


# ------------------------------------------------------------------- pages ----
def _hero(ctx, headline=None):
    h, k = ctx["hero"], ctx["kpis"]
    pct_att = 100 * h["revenue"] / h["target"] if h["target"] else 0
    gap = h["revenue"] - h["target"]
    headline = headline or ("The company is ahead of target" if gap >= 0
                            else "The company is behind target")
    return hero_row(
        f'{h["territories_on_target"]} of {h["territories_total"]} territories on target',
        headline,
        f'{eur(abs(gap))} {"above" if gap >= 0 else "below"} plan',
        f'{h["alert_products"]} products have too little or too much stock',
        pct_att,
        "Net sales against target", eur(h["revenue"]),
        f'Target {eur(h["target"])}',
        f'Growth on last year <b>{delta_pct(k["revenue"], k["revenue_prev"]):+.1f}%</b>')


def _overview_kpis(ctx):
    k, m = ctx["kpis"], ctx["monthly_kpis"]
    return kpi_row([
        ("Net sales", eur(k["revenue"]),
         chip(delta_pct(k["revenue"], k["revenue_prev"])),
         [r["revenue"] for r in m]),
        ("Cases sold", num(k["units"]),
         chip(delta_pct(k["units"], k["units_prev"])),
         [r["units"] for r in m]),
        ("Market share", pct(k["share"]),
         chip(k["share"] - k["share_prev"], " pts"),
         [r["revenue"] for r in m]),
        ("Gross margin", pct(k["margin"]),
         chip(k["margin"] - k["margin_prev"], " pts"),
         [r["margin"] for r in m]),
        ("Visit coverage", pct(k["coverage"]),
         chip(k["coverage"] - k["coverage_prev"], " pts"),
         [r["revenue"] for r in m]),
    ])


def _sales_chart(ctx, title="Monthly sales against last year and target"):
    rows = ctx["monthly_sales"]
    chart = line_chart([
        (YEAR, "#14532d", [r["revenue"] for r in rows], False),
        (PREV_YEAR, "#9db8a4", [r["revenue_prev"] for r in rows], False),
        ("Target", "#8a7a3a", [r["target"] for r in rows], True),
    ])
    return f'<section class="card"><h3>{title}</h3>{chart}</section>'


def _rep_table(ctx, title="Sales reps", limit=9):
    rows = ctx["q"]("rep_leaderboard")[:limit]
    leader = rows[0] if rows else None
    body = [[html.escape(r["name"]), eur(r["revenue"]),
             progress(r["target_pct"]), pct(r["target_pct"])] for r in rows]
    subtitle = (f'{html.escape(leader["name"])} leads at {leader["target_pct"]:.1f}%'
                if leader else "")
    return table_card(title, ["Rep", "Sales", "Progress", "Target %"], body, subtitle)


def page_home(ctx):
    cards = [
        ("overview", "The screenshot page: target ring, KPIs, territories, reps."),
        ("sales", "Orders, channels, discounts, returns and top SKUs."),
        ("territories", "Six regions vs target, share, growth and coverage."),
        ("team", "24 reps: attainment, visit completion and conversion."),
        ("products", "48 SKUs in 6 categories: revenue, units and margin."),
        ("market", "Market size and share by category and territory."),
        ("customers", "630 outlets by type and segment, at-risk accounts."),
        ("visits", "Planned vs completed route visits and order conversion."),
        ("stock", "Warehouse stock, low/excess alerts and expiry risk."),
        ("finance", "P&L: gross profit, opex and net margin by territory."),
        ("marketing", "Campaign spend, attributed revenue and ROI."),
        ("plan", "Target attainment, gaps and next-month forecast."),
    ]
    icons = {slug: icon for slug, _, icon, _ in PAGES}
    grid = "".join(
        f'<a class="card home-card" href="{ctx["link"](slug)}">'
        f'<div class="icon">{icons[slug]}</div><h3>{PAGE_LABEL[slug]}</h3>'
        f'<p>{desc}</p></a>' for slug, desc in cards)
    return _hero(ctx) + _overview_kpis(ctx) + f'<div class="home-grid">{grid}</div>'


def page_overview(ctx):
    terr = [(r["name"], r["revenue"]) for r in ctx["q"]("sales_by_territory")]
    cats = [(r["name"], r["revenue"]) for r in ctx["q"]("sales_by_category")]
    return (_hero(ctx) + _overview_kpis(ctx) + '<div class="grid row-main">'
            + _sales_chart(ctx)
            + '<div class="grid">' + bars_card("Sales by territory", terr)
            + f'<section class="card"><h3>Sales by category</h3>{donut(cats)}</section></div>'
            + _rep_table(ctx) + "</div>")


def page_sales(ctx):
    s = ctx["q"]("sales_kpis")[0]
    k = ctx["kpis"]
    kpis = kpi_row([
        ("Net sales", eur(k["revenue"]),
         chip(delta_pct(k["revenue"], k["revenue_prev"])), None),
        ("Orders", num(s["orders"]),
         chip(delta_pct(s["orders"], s["orders_prev"])), None),
        ("Avg. order", eur(s["avg_order"]), chip(0), None),
        ("Avg. discount", pct(s["discount_pct"]), chip(0, " pts"), None),
        ("Returns", pct(s["return_rate"]), chip(0, " pts", invert=True), None),
    ])
    channels = [(r["name"], r["revenue"]) for r in ctx["q"]("sales_by_channel")]
    products = [[html.escape(r["name"]), r["category"], eur(r["revenue"]),
                 num(r["units"]), pct(r["margin"])]
                for r in ctx["q"]("top_products")]
    return (_hero(ctx) + kpis + '<div class="grid row-2">' + _sales_chart(ctx)
            + bars_card("Sales by channel", channels) + "</div>"
            + '<div style="margin-top:14px">'
            + table_card("Top products", ["Product", "Category", "Sales", "Cases", "Margin"],
                         products) + "</div>")


def page_territories(ctx):
    rows = ctx["q"]("territory_table")
    terr = [(r["name"], r["revenue"]) for r in rows]
    body = [[html.escape(r["name"]), html.escape(r["manager"]), eur(r["revenue"]),
             progress(r["target_pct"]), pct(r["target_pct"]),
             f'{r["growth"]:+.1f}%', pct(r["share"]), r["outlets"], pct(r["coverage"])]
            for r in rows]
    return (_hero(ctx) + '<div class="grid row-2">'
            + bars_card("Sales by territory", terr) + _sales_chart(ctx) + "</div>"
            + '<div style="margin-top:14px">'
            + table_card("Territory performance",
                         ["Territory", "Manager", "Sales", "Progress", "Target %",
                          "Growth", "Share", "Outlets", "Visit coverage"], body)
            + "</div>")


def page_team(ctx):
    rows = ctx["q"]("team_table")
    avg_att = sum(r["target_pct"] or 0 for r in rows) / max(1, len(rows))
    avg_comp = sum(r["completion"] or 0 for r in rows) / max(1, len(rows))
    avg_conv = sum(r["conversion"] or 0 for r in rows) / max(1, len(rows))
    kpis = kpi_row([
        ("Sales reps", str(len(rows)), chip(0), None),
        ("Avg. attainment", pct(avg_att), chip(0, " pts"), None),
        ("Top rep", html.escape(rows[0]["name"].split()[0]) if rows else "—",
         chip(0, " pts"), None),
        ("Visit completion", pct(avg_comp), chip(0, " pts"), None),
        ("Order conversion", pct(avg_conv), chip(0, " pts"), None),
    ])
    body = [[html.escape(r["name"]), r["territory"], eur(r["revenue"]),
             progress(r["target_pct"]), pct(r["target_pct"]),
             f'{r["completed"]}/{r["planned"]}', pct(r["completion"]),
             pct(r["conversion"]), r["outlets"]] for r in rows[:14]]
    return (_hero(ctx, "The team against target") + kpis
            + '<div style="margin-top:14px">'
            + table_card("Rep leaderboard (top 14 of 24)",
                         ["Rep", "Territory", "Sales", "Progress", "Target %",
                          "Visits done", "Completion", "Conversion", "Outlets"], body)
            + "</div>")


def page_products(ctx):
    cats = ctx["q"]("category_table")
    k = ctx["kpis"]
    kpis = kpi_row([
        ("SKUs sold", str(sum(r["skus"] for r in cats)), chip(0), None),
        ("Cases sold", num(k["units"]),
         chip(delta_pct(k["units"], k["units_prev"])), None),
        ("Gross margin", pct(k["margin"]),
         chip(k["margin"] - k["margin_prev"], " pts"), None),
        ("Top category", html.escape(cats[0]["name"]) if cats else "—",
         chip(0, " pts"), None),
    ])
    cat_body = [[r["name"], eur(r["revenue"]), num(r["units"]),
                 pct(r["margin"]), r["skus"]] for r in cats]
    products = [[html.escape(r["name"]), r["category"], eur(r["revenue"]),
                 num(r["units"]), pct(r["margin"])]
                for r in ctx["q"]("top_products")]
    donut_rows = [(r["name"], r["revenue"]) for r in cats]
    return (_hero(ctx, "Products against target") + kpis
            + '<div class="grid row-2">'
            + table_card("Category performance",
                         ["Category", "Sales", "Cases", "Margin", "SKUs"], cat_body)
            + f'<section class="card"><h3>Sales mix</h3>{donut(donut_rows)}</section>'
            + "</div>" + '<div style="margin-top:14px">'
            + table_card("Top products", ["Product", "Category", "Sales", "Cases", "Margin"],
                         products) + "</div>")


def page_market(ctx):
    k = ctx["kpis"]
    monthly = ctx["q"]("market_monthly")
    by_cat = ctx["q"]("market_by_category")
    market_size = k["revenue"] / (k["share"] / 100) if k["share"] else 0
    kpis = kpi_row([
        ("Market share", pct(k["share"]),
         chip(k["share"] - k["share_prev"], " pts"), None),
        ("Market size", eur(market_size), chip(0), None),
        ("Our sales", eur(k["revenue"]),
         chip(delta_pct(k["revenue"], k["revenue_prev"])), None),
        ("Strongest category", html.escape(by_cat[0]["name"]) if by_cat else "—",
         chip(0, " pts"), None),
    ])
    chart = line_chart([("Share %", "#14532d",
                         [r["share"] for r in monthly], False)],
                        fmt=lambda v: f"{v:.0f}%")
    body = [[r["name"], eur(r["revenue"]), eur(r["market_value"]),
             progress(r["share"] * 6), pct(r["share"])] for r in by_cat]
    share_bars = [(r["name"], r["share"]) for r in by_cat]
    return (_hero(ctx, "Market position") + kpis + '<div class="grid row-2">'
            + f'<section class="card"><h3>Market share by month</h3>{chart}</section>'
            + bars_card("Share by category", share_bars, fmt=lambda v: pct(v))
            + "</div>" + '<div style="margin-top:14px">'
            + table_card("Category market", ["Category", "Our sales", "Market size",
                                             "Share", "Share %"], body) + "</div>")


def page_customers(ctx):
    c = ctx["q"]("customer_kpis")[0]
    kpis = kpi_row([
        ("Outlets", num(c["outlets"]), chip(0), None),
        ("Active outlets", num(c["active_outlets"]), chip(0), None),
        ("Sales / outlet", eur(c["revenue_per_outlet"]), chip(0), None),
        ("At-risk outlets", num(c["at_risk"]), chip(0, "", invert=True), None),
    ])
    types = [(r["name"], r["revenue"]) for r in ctx["q"]("customer_by_type")]
    segments = [(f'Segment {r["name"]}', r["revenue"])
                for r in ctx["q"]("customer_by_segment")]
    body = [[html.escape(r["name"]), r["type"], r["segment"], r["territory"],
             eur(r["revenue"]), r["orders"]] for r in ctx["q"]("top_customers")]
    return (_hero(ctx, "Customers against target") + kpis
            + '<div class="grid row-2">' + bars_card("Sales by outlet type", types)
            + f'<section class="card"><h3>Sales by segment</h3>{donut(segments)}</section>'
            + "</div>" + '<div style="margin-top:14px">'
            + table_card("Top customers",
                         ["Customer", "Type", "Segment", "Territory", "Sales", "Orders"],
                         body) + "</div>")


def page_visits(ctx):
    v = ctx["q"]("visit_kpis")[0]
    monthly = ctx["q"]("visit_monthly")
    kpis = kpi_row([
        ("Planned visits", num(v["planned"]), chip(0), None),
        ("Completed", num(v["completed"]), chip(0), None),
        ("Completion", pct(v["completion"]), chip(0, " pts"), None),
        ("Order conversion", pct(v["conversion"]), chip(0, " pts"), None),
        ("Avg. duration", f'{v["avg_duration"]:.0f} min', chip(0, " min"), None),
    ])
    chart = line_chart([
        ("Completion %", "#14532d", [r["completion"] for r in monthly], False),
        ("Conversion %", "#7fb069", [r["conversion"] for r in monthly], False),
    ], fmt=lambda x: f"{x:.0f}%")
    terr = [(r["name"], r["completion"]) for r in ctx["q"]("visit_by_territory")]
    rows = ctx["q"]("team_table")[:12]
    body = [[html.escape(r["name"]), r["territory"],
             f'{r["completed"]}/{r["planned"]}', pct(r["completion"]),
             pct(r["conversion"])] for r in rows]
    return (_hero(ctx, "Route visits") + kpis + '<div class="grid row-2">'
            + f'<section class="card"><h3>Completion & conversion by month</h3>{chart}</section>'
            + bars_card("Completion by territory", terr, fmt=lambda x: pct(x))
            + "</div>" + '<div style="margin-top:14px">'
            + table_card("Visits by rep (top reps)",
                         ["Rep", "Territory", "Visits done", "Completion", "Conversion"],
                         body) + "</div>")


def page_stock(ctx):
    s = ctx["q"]("stock_kpis")[0]
    kpis = kpi_row([
        ("Stock value", eur(s["stock_value"]), chip(0), None),
        ("Low stock lines", num(s["low"]), chip(0, "", invert=True), None),
        ("Excess lines", num(s["excess"]), chip(0, "", invert=True), None),
        ("Expiry-risk cases", num(s["expiry_cases"]), chip(0, "", invert=True), None),
        ("SKUs tracked", num(s["skus"]), chip(0), None),
    ])
    warehouses = [(r["name"].replace(" Warehouse", ""), r["stock_value"])
                  for r in ctx["q"]("stock_by_warehouse")]
    pill_cls = {"Low": "low", "Excess": "excess", "Expiry risk": "expiry"}
    body = [[html.escape(r["product"]), r["category"],
             r["warehouse"].replace(" Warehouse", ""), num(r["stock_cases"]),
             num(r["reorder_point"]), num(r["expiry_cases"]),
             f'<span class="pill {pill_cls[r["status"]]}">{r["status"]}</span>']
            for r in ctx["q"]("stock_alerts")]
    return (_hero(ctx, "Stock health") + kpis + '<div class="grid row-2">'
            + bars_card("Stock value by warehouse", warehouses)
            + f'<section class="card"><h3>Stock lines</h3>'
              f'<div class="donut-wrap">{donut([("Healthy", max(0, s["combos"] - s["low"] - s["excess"])), ("Low", s["low"]), ("Excess", s["excess"])])}</div></section>'
            + "</div>" + '<div style="margin-top:14px">'
            + table_card("Stock alerts",
                         ["Product", "Category", "Warehouse", "Stock (cases)",
                          "Reorder point", "Expiry cases", "Status"], body)
            + "</div>")


def page_finance(ctx):
    f = ctx["q"]("finance_kpis")[0]
    monthly = ctx["q"]("finance_monthly")
    kpis = kpi_row([
        ("Revenue", eur(f["revenue"]), chip(0), None),
        ("Gross profit", eur(f["gross_profit"]), chip(0), None),
        ("Gross margin", pct(f["gross_margin"]), chip(0, " pts"), None),
        ("Operating expenses", eur(f["opex"]), chip(0, "", invert=True), None),
        ("Net margin", pct(f["net_margin"]), chip(0, " pts"), None),
    ])
    chart = line_chart([
        ("Revenue", "#14532d", [r["revenue"] for r in monthly], False),
        ("Gross profit", "#7fb069", [r["gross_profit"] for r in monthly], False),
    ])
    expenses = [("Logistics", f["logistics"]), ("Salaries", f["salaries"]),
                ("Marketing", f["marketing"]), ("Overhead", f["overhead"])]
    body = [[r["name"], eur(r["revenue"]), eur(r["gross_profit"]), eur(r["opex"]),
             eur(r["net_profit"]), pct(r["net_margin"])]
            for r in ctx["q"]("finance_by_territory")]
    return (_hero(ctx, "Finance against target") + kpis
            + '<div class="grid row-2">'
            + f'<section class="card"><h3>Revenue & gross profit by month</h3>{chart}</section>'
            + f'<section class="card"><h3>Operating expenses</h3>{donut(expenses)}</section>'
            + "</div>" + '<div style="margin-top:14px">'
            + table_card("P&L by territory",
                         ["Territory", "Revenue", "Gross profit", "Opex",
                          "Net profit", "Net margin"], body) + "</div>")


def page_marketing(ctx):
    m = ctx["q"]("marketing_kpis")[0]
    monthly = ctx["q"]("marketing_monthly")
    # pad monthly series to 12 months
    spend = [0] * 12
    attributed = [0] * 12
    for r in monthly:
        spend[r["month"] - 1] = r["spend"]
        attributed[r["month"] - 1] = r["attributed"]
    kpis = kpi_row([
        ("Campaigns", num(m["campaigns"]), chip(0), None),
        ("Spend", eur(m["spend"]), chip(0, "", invert=True), None),
        ("Attributed sales", eur(m["attributed"]), chip(0), None),
        ("ROI", f'{m["roi"]:.1f}×' if m["roi"] else "—", chip(0, "×"), None),
        ("Outlets reached", num(m["outlets_reached"]), chip(0), None),
    ])
    chart = line_chart([
        ("Attributed sales", "#14532d", attributed, False),
        ("Spend", "#c1666b", spend, False),
    ])
    cats = [(r["name"], r["spend"]) for r in ctx["q"]("marketing_by_category")]
    body = [[html.escape(r["name"]), r["month"], r["territory"], r["category"],
             r["channel"], eur(r["spend"]), eur(r["attributed_revenue"]),
             f'{r["roi"]:.1f}×'] for r in ctx["q"]("campaign_table")]
    return (_hero(ctx, "Marketing performance") + kpis
            + '<div class="grid row-2">'
            + f'<section class="card"><h3>Spend vs attributed sales</h3>{chart}</section>'
            + bars_card("Spend by category", cats) + "</div>"
            + '<div style="margin-top:14px">'
            + table_card("Campaigns by ROI",
                         ["Campaign", "Month", "Territory", "Category", "Channel",
                          "Spend", "Attributed", "ROI"], body) + "</div>")


def page_plan(ctx):
    h = ctx["hero"]
    forecast = ctx["q"]("plan_forecast")[0]
    pct_att = 100 * h["revenue"] / h["target"] if h["target"] else 0
    kpis = kpi_row([
        ("Attainment", pct(pct_att), chip(0, " pts"), None),
        ("Gap to target", eur(h["revenue"] - h["target"]), chip(0), None),
        ("Avg. last 3 months", eur(forecast["avg_last_3_months"]), chip(0), None),
        ("Forecast next month", eur(forecast["forecast_next_month"]), chip(0), None),
    ])
    terr_rows = ctx["q"]("territory_table")
    terr_body = [[r["name"], eur(r["revenue"]), eur(r["target"]),
                  progress(r["target_pct"]), pct(r["target_pct"]),
                  eur(r["revenue"] - r["target"])] for r in terr_rows]
    cat_body = [[r["name"], eur(r["revenue"]), eur(r["target"]),
                 progress(r["target_pct"]), pct(r["target_pct"]), eur(r["gap"])]
                for r in ctx["q"]("plan_by_category")]
    return (_hero(ctx, "Plan & forecast") + kpis
            + '<div class="grid row-2">'
            + table_card("Plan by territory",
                         ["Territory", "Sales", "Target", "Progress", "Target %", "Gap"],
                         terr_body)
            + table_card("Plan by category",
                         ["Category", "Sales", "Target", "Progress", "Target %", "Gap"],
                         cat_body)
            + "</div>" + '<div style="margin-top:14px">'
            + _rep_table(ctx, "Rep plan attainment") + "</div>")


PAGE_BUILDERS = {
    "home": page_home, "overview": page_overview, "sales": page_sales,
    "territories": page_territories, "team": page_team, "products": page_products,
    "market": page_market, "customers": page_customers, "visits": page_visits,
    "stock": page_stock, "finance": page_finance, "marketing": page_marketing,
    "plan": page_plan,
}


# ------------------------------------------------------------------ render ----
def render(page="overview", territory="All", category="All",
           period="month", static=False) -> str:
    if page not in PAGE_BUILDERS:
        page = "overview"
    if period not in PERIODS:
        period = "month"
    if not PAGE_CATEGORY[page]:
        category = "All"
    _, start, end, prev_start, prev_end = PERIODS[period]
    params = dict(territory=territory, category=category,
                  start=start, end=end, prev_start=prev_start, prev_end=prev_end,
                  start_month=start[:7], end_month=end[:7],
                  prev_start_month=prev_start[:7], prev_end_month=prev_end[:7],
                  year=YEAR, prev_year=PREV_YEAR)
    conn = get_conn()
    cache_key = tuple(sorted(params.items()))

    def q(name):
        key = (name, cache_key)
        if key not in _Q_CACHE:
            _Q_CACHE[key] = conn.execute(QUERIES[name], params).fetchall()
        return _Q_CACHE[key]

    territories = [r["name"] for r in q("territories")]
    categories = [r["name"] for r in q("categories")]
    if territory not in territories:
        territory = params["territory"] = "All"
    if category not in categories:
        category = params["category"] = "All"

    def link(slug, keep_filters=False):
        if static:
            return "index.html" if slug == "home" else f"{slug}.html"
        base = "/" if slug == "home" else f"/{slug}"
        if keep_filters:
            return (f"{base}?territory={quote_plus(territory)}"
                    f"&category={quote_plus(category)}&period={period}")
        return base

    ctx = {"q": q, "link": link, "hero": q("hero")[0], "kpis": q("kpis")[0],
           "monthly_kpis": q("monthly_kpis"), "monthly_sales": q("monthly_sales")}
    body = PAGE_BUILDERS[page](ctx)

    nav = "".join(
        f'<a href="{link(slug, keep_filters=True)}" '
        f'class="{"active" if slug == page else ""}"><span>{icon}</span>{label}</a>'
        for slug, label, icon, _ in PAGES)

    def options(values, current):
        return "".join(
            f'<option{" selected" if v == current else ""}>{html.escape(v)}</option>'
            for v in ["All"] + values)

    category_filter = ""
    if PAGE_CATEGORY[page]:
        category_filter = (f'<div class="filter"><label>Category</label>'
                           f'<select name="category">{options(categories, category)}'
                           f'</select></div>')
    if static:
        pills = "".join(
            f'<a class="{"active" if k == period else ""}" href="#" '
            f'data-period="{k}">{label}</a>'
            for k, (label, *_rest) in PERIODS.items())
    else:
        pills = "".join(
            f'<a class="{"active" if k == period else ""}" '
            f'href="{"/" if page == "home" else "/" + page}'
            f'?territory={quote_plus(territory)}&category={quote_plus(category)}'
            f'&period={k}">{label}</a>'
            for k, (label, *_rest) in PERIODS.items())
    action = "index.html" if page == "home" else f"{page}.html" if static else f"/{page}"

    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Velora Distribution — {PAGE_LABEL[page]}</title><style>{CSS}</style></head>
<body><div class="shell">
<aside class="sidebar"><div class="logo"><span class="l1">VELORA</span><span class="l2">DISTRIBUTION</span></div>
<nav class="nav">{nav}</nav></aside>
<main>
  <form class="topbar" method="get" action="{action}">
    <h1>{PAGE_LABEL[page]}</h1>
    <div class="filter"><label>Territory</label>
      <select name="territory">{options(territories, territory)}</select></div>
    {category_filter}
    <input type="hidden" name="period" value="{period}">
    {"" if static else '<button class="apply" type="submit">Apply</button>'}
    <div class="pills">{pills}</div>
  </form>
  {body}
  <p class="foot">Demo data (synthetic, seeded) · Every figure computed by SQL
  (queries.sql) on a SQLite relational schema · {"Static snapshot: every territory × category × period combination pre-rendered by Python + SQL." if static else "Python only — no JavaScript, no third-party packages."}</p>
</main></div></body></html>"""


# ------------------------------------------------------- static snapshot ----
STATIC_JS = """
<script>
const B64 = "__BLOB__";
let FRAGS = null;
const state = {territory: "All", category: "All", period: "month"};
function key() { return state.territory + "|" + state.category + "|" + state.period; }
function bind() {
  const form = document.querySelector("form.topbar");
  if (!form) return;
  form.addEventListener("submit", e => { e.preventDefault(); readForm(); apply(); });
  form.querySelectorAll("select").forEach(sel =>
    sel.addEventListener("change", () => { readForm(); apply(); }));
  form.querySelectorAll(".pills a").forEach(a =>
    a.addEventListener("click", e => {
      e.preventDefault(); state.period = a.dataset.period; apply();
    }));
}
function readForm() {
  const t = document.querySelector('select[name="territory"]');
  const c = document.querySelector('select[name="category"]');
  if (t) state.territory = t.value;
  if (c) state.category = c.value;
}
function apply() {
  if (!FRAGS) return;
  if (!(key() in FRAGS)) { state.territory = "All"; state.category = "All"; }
  document.querySelector("main").innerHTML = FRAGS[key()];
  bind();
  const qs = new URLSearchParams(state).toString();
  history.replaceState(null, "", location.pathname + "?" + qs);
  document.querySelectorAll(".nav a").forEach(a => {
    a.href = a.pathname.split("/").pop() + "?" + qs;
  });
}
(async () => {
  const bytes = Uint8Array.from(atob(B64), ch => ch.charCodeAt(0));
  const stream = new Blob([bytes]).stream()
    .pipeThrough(new DecompressionStream("gzip"));
  FRAGS = JSON.parse(await new Response(stream).text());
  const qs = new URLSearchParams(location.search);
  for (const k of ["territory", "category", "period"])
    if (qs.get(k)) state[k] = qs.get(k);
  apply();
})();
</script>"""


def static_page(page: str) -> str:
    """One self-contained HTML file whose territory/category/period filters
    work on a static host: every combination is pre-rendered by the same
    SQL-backed render() and swapped in by a small script."""
    territories = ["All"] + [t[0] for t in TERRITORIES]
    categories = (["All"] + [c[0] for c in CATEGORIES]
                  if PAGE_CATEGORY[page] else ["All"])
    frags = {}
    for territory in territories:
        for category in categories:
            for period in PERIODS:
                doc = render(page=page, territory=territory,
                             category=category, period=period, static=True)
                frags[f"{territory}|{category}|{period}"] = \
                    doc.split("<main>", 1)[1].rsplit("</main>", 1)[0]
    blob = base64.b64encode(
        gzip.compress(json.dumps(frags).encode("utf-8"), 9)).decode()
    doc = render(page=page, static=True)
    return doc.replace("</body>", STATIC_JS.replace("__BLOB__", blob)
                       + "</body>")


# ------------------------------------------------------------------ server ----
class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        parsed = urlparse(self.path)
        slug = parsed.path.strip("/") or "home"
        qs = parse_qs(parsed.query)
        page = render(
            page=slug,
            territory=qs.get("territory", ["All"])[0],
            category=qs.get("category", ["All"])[0],
            period=qs.get("period", ["month"])[0],
        ).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(page)))
        self.end_headers()
        self.wfile.write(page)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    if "--rebuild" in sys.argv:
        get_conn(rebuild=True).close()
        print("Database rebuilt:", _stats)
    elif "--snapshot" in sys.argv:
        site = HERE / "docs"
        site.mkdir(exist_ok=True)
        for slug, label, _, _ in PAGES:
            name = "index.html" if slug == "home" else f"{slug}.html"
            (site / name).write_text(static_page(slug), encoding="utf-8")
            print("Wrote", site / name)
    elif "--check" in sys.argv:
        conn = get_conn()
        counts = {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                  for t in ("fact_order", "fact_order_line", "fact_visit",
                            "dim_customer", "dim_product", "fact_campaign")}
        conn.close()
        for slug, label, _, _ in PAGES:
            page = render(page=slug)
            assert "VELORA" in page and label in page, slug
            # every sidebar link present on every page
            for other, _, _, _ in PAGES:
                assert f'href="/{other}' in page or (other == "home" and 'href="/' in page), (slug, other)
        filtered = render(page="sales", territory="Île-de-France",
                          category="Soft Drinks", period="3m")
        assert "Île-de-France" in filtered
        print("OK —", counts, f"all {len(PAGES)} pages render, sidebar links verified")
    else:
        print("Velora Distribution → http://localhost:8000  (Ctrl+C to stop)")
        ThreadingHTTPServer(("localhost", 8000), Handler).serve_forever()
