-- Velora Distribution — FMCG route-to-market star schema (SQLite)
-- Dimensions + facts for every sidebar page:
-- Sales, Territories, Team, Products, Market, Customers, Visits,
-- Stock, Finance, Marketing, Plan.

PRAGMA foreign_keys = ON;

CREATE TABLE dim_territory (
    territory_id INTEGER PRIMARY KEY,
    name         TEXT NOT NULL UNIQUE,
    manager      TEXT NOT NULL
);

CREATE TABLE dim_category (
    category_id INTEGER PRIMARY KEY,
    name        TEXT NOT NULL UNIQUE
);

CREATE TABLE dim_product (
    product_id  INTEGER PRIMARY KEY,
    name        TEXT NOT NULL,
    brand       TEXT NOT NULL,
    category_id INTEGER NOT NULL REFERENCES dim_category (category_id),
    pack        TEXT NOT NULL,
    list_price  REAL NOT NULL,   -- EGP per case
    unit_cost   REAL NOT NULL
);

CREATE TABLE dim_rep (
    rep_id       INTEGER PRIMARY KEY,
    name         TEXT NOT NULL,
    territory_id INTEGER NOT NULL REFERENCES dim_territory (territory_id),
    role         TEXT NOT NULL,
    skill        REAL NOT NULL
);

CREATE TABLE dim_customer (
    customer_id  INTEGER PRIMARY KEY,
    name         TEXT NOT NULL,
    type         TEXT NOT NULL,  -- Supermarket / Convenience / Café / Kiosk / Restaurant
    segment      TEXT NOT NULL,  -- A / B / C
    territory_id INTEGER NOT NULL REFERENCES dim_territory (territory_id),
    rep_id       INTEGER NOT NULL REFERENCES dim_rep (rep_id)
);

CREATE TABLE dim_warehouse (
    warehouse_id INTEGER PRIMARY KEY,
    name         TEXT NOT NULL,
    territory_id INTEGER NOT NULL REFERENCES dim_territory (territory_id)
);

CREATE TABLE fact_order (
    order_id     INTEGER PRIMARY KEY,
    ordered_on   TEXT NOT NULL,
    customer_id  INTEGER NOT NULL REFERENCES dim_customer (customer_id),
    rep_id       INTEGER NOT NULL REFERENCES dim_rep (rep_id),
    territory_id INTEGER NOT NULL REFERENCES dim_territory (territory_id),
    channel      TEXT NOT NULL,  -- Rep visit / Phone / WhatsApp / Distributor
    status       TEXT NOT NULL   -- Delivered / Partial / Returned
);

CREATE TABLE fact_order_line (
    order_id   INTEGER NOT NULL REFERENCES fact_order (order_id),
    product_id INTEGER NOT NULL REFERENCES dim_product (product_id),
    qty_cases  INTEGER NOT NULL,
    unit_price REAL NOT NULL,
    discount   REAL NOT NULL,    -- fraction 0..0.18
    revenue    REAL NOT NULL,    -- qty * price * (1 - discount)
    cost       REAL NOT NULL,
    PRIMARY KEY (order_id, product_id)
);

CREATE TABLE fact_visit (
    visit_id     INTEGER PRIMARY KEY,
    visited_on   TEXT NOT NULL,
    rep_id       INTEGER NOT NULL REFERENCES dim_rep (rep_id),
    customer_id  INTEGER NOT NULL REFERENCES dim_customer (customer_id),
    territory_id INTEGER NOT NULL REFERENCES dim_territory (territory_id),
    planned      INTEGER NOT NULL,
    completed    INTEGER NOT NULL,
    order_taken  INTEGER NOT NULL,
    duration_min INTEGER NOT NULL
);

CREATE TABLE fact_stock (
    month        TEXT NOT NULL,  -- YYYY-MM snapshot
    warehouse_id INTEGER NOT NULL REFERENCES dim_warehouse (warehouse_id),
    product_id   INTEGER NOT NULL REFERENCES dim_product (product_id),
    stock_cases  INTEGER NOT NULL,
    reorder_point INTEGER NOT NULL,
    expiry_cases INTEGER NOT NULL,
    PRIMARY KEY (month, warehouse_id, product_id)
);

CREATE TABLE fact_market (
    month         TEXT NOT NULL,
    territory_id  INTEGER NOT NULL REFERENCES dim_territory (territory_id),
    category_id   INTEGER NOT NULL REFERENCES dim_category (category_id),
    market_value  REAL NOT NULL,  -- total category market, EGP
    PRIMARY KEY (month, territory_id, category_id)
);

CREATE TABLE fact_target (
    month          TEXT NOT NULL,
    territory_id   INTEGER NOT NULL REFERENCES dim_territory (territory_id),
    category_id    INTEGER NOT NULL REFERENCES dim_category (category_id),
    target_revenue REAL NOT NULL,
    PRIMARY KEY (month, territory_id, category_id)
);

CREATE TABLE fact_rep_target (
    month          TEXT NOT NULL,
    rep_id         INTEGER NOT NULL REFERENCES dim_rep (rep_id),
    target_revenue REAL NOT NULL,
    PRIMARY KEY (month, rep_id)
);

CREATE TABLE fact_campaign (
    campaign_id       INTEGER PRIMARY KEY,
    name              TEXT NOT NULL,
    month             TEXT NOT NULL,
    territory_id      INTEGER NOT NULL REFERENCES dim_territory (territory_id),
    category_id       INTEGER NOT NULL REFERENCES dim_category (category_id),
    channel           TEXT NOT NULL,
    spend             REAL NOT NULL,
    outlets_reached   INTEGER NOT NULL,
    attributed_revenue REAL NOT NULL
);

CREATE TABLE fact_expense (
    month        TEXT NOT NULL,
    territory_id INTEGER NOT NULL REFERENCES dim_territory (territory_id),
    logistics    REAL NOT NULL,
    salaries     REAL NOT NULL,
    marketing    REAL NOT NULL,
    overhead     REAL NOT NULL,
    PRIMARY KEY (month, territory_id)
);

CREATE INDEX idx_order_date      ON fact_order (ordered_on);
CREATE INDEX idx_order_territory ON fact_order (territory_id);
CREATE INDEX idx_line_product    ON fact_order_line (product_id);
CREATE INDEX idx_visit_date      ON fact_visit (visited_on);
CREATE INDEX idx_customer_terr   ON dim_customer (territory_id);
