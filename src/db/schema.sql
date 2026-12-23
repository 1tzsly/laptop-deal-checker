-- Applied by src/db/repository.py before every load, so it must stay idempotent.

-- One row per saved page already loaded, recognised by its content.
CREATE TABLE IF NOT EXISTS ingested_files (
    sha256      TEXT PRIMARY KEY,
    file_name   TEXT NOT NULL,
    ad_count    INTEGER NOT NULL,
    ingested_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- The latest version of each ad, limited to non-identifying fields.
CREATE TABLE IF NOT EXISTS raw_ads (
    id               TEXT PRIMARY KEY,
    title            TEXT NOT NULL,
    description      TEXT NOT NULL,
    price            INTEGER,
    city             TEXT NOT NULL,
    date             TEXT NOT NULL,
    condition        TEXT NOT NULL,
    seller_type      TEXT NOT NULL CHECK (seller_type IN ('shop', 'private', 'unknown')),
    rejection_reason TEXT,  -- NULL when the ad is in clean_ads
    ingested_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Accepted gaming laptops. Unknown text specs hold 'unknown', unknown numbers NULL.
CREATE TABLE IF NOT EXISTS clean_ads (
    id                TEXT PRIMARY KEY REFERENCES raw_ads (id) ON DELETE CASCADE,
    title             TEXT NOT NULL,
    price             INTEGER NOT NULL,
    adjusted_price    INTEGER NOT NULL,
    city              TEXT NOT NULL,
    date              TEXT NOT NULL,
    seller_type       TEXT NOT NULL,
    brand             TEXT NOT NULL,
    model             TEXT NOT NULL,
    cpu               TEXT NOT NULL,
    gpu               TEXT NOT NULL,
    gpu_wattage       INTEGER,
    ram_gb            INTEGER,
    storage_gb        INTEGER,
    storage_type      TEXT NOT NULL,
    screen_size       DOUBLE PRECISION,
    screen_resolution TEXT NOT NULL,
    screen_hz         INTEGER,
    condition         TEXT NOT NULL,
    conflicts         TEXT[] NOT NULL,
    cpu_source        TEXT NOT NULL,   -- 'ad', 'table' or 'unknown'
    likely_cpus       TEXT[] NOT NULL  -- possible CPUs the ad does not state
);
-- For databases created before these two columns existed.
ALTER TABLE clean_ads ADD COLUMN IF NOT EXISTS cpu_source TEXT NOT NULL DEFAULT 'unknown';
ALTER TABLE clean_ads ADD COLUMN IF NOT EXISTS likely_cpus TEXT[] NOT NULL DEFAULT '{}';

-- The price of each ad on each day a page showing it was loaded.
CREATE TABLE IF NOT EXISTS price_history (
    ad_id   TEXT NOT NULL,
    seen_on DATE NOT NULL DEFAULT CURRENT_DATE,
    price   INTEGER NOT NULL,
    PRIMARY KEY (ad_id, seen_on)
);

CREATE TABLE IF NOT EXISTS price_stats (
    match_level    TEXT NOT NULL,
    model          TEXT NOT NULL,  -- '' at the two gpu+cpu levels
    gpu            TEXT NOT NULL,
    cpu            TEXT NOT NULL,  -- CPU family and generation at the 'gpu+cpu family' level
    condition_band TEXT NOT NULL,  -- '' at the two gpu+cpu levels
    ad_count       INTEGER NOT NULL,
    q1             DOUBLE PRECISION NOT NULL,
    median         DOUBLE PRECISION NOT NULL,
    q3             DOUBLE PRECISION NOT NULL,
    shop_count     INTEGER NOT NULL,
    private_count  INTEGER NOT NULL,
    computed_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (match_level, model, gpu, cpu, condition_band)
);

-- Median asking price of used ads per GPU and day, and the change since the previous date
-- on file for that GPU. clean_ads holds only accepted ads, so new and sealed ones are
-- the only ones left to exclude.
CREATE OR REPLACE VIEW gpu_price_trend AS
WITH daily AS (
    SELECT c.gpu,
           h.seen_on,
           count(*) AS ad_count,
           percentile_cont(0.5) WITHIN GROUP (ORDER BY h.price) AS median_price
    FROM price_history h
    JOIN clean_ads c ON c.id = h.ad_id
    WHERE c.condition <> 'new' AND c.gpu <> 'unknown'
    GROUP BY c.gpu, h.seen_on
)
SELECT gpu,
       seen_on,
       ad_count,
       median_price,
       median_price - lag(median_price) OVER (PARTITION BY gpu ORDER BY seen_on) AS change
FROM daily
ORDER BY gpu, seen_on;
