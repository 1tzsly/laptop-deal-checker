# laptop-deal-checker

[![CI](https://github.com/1tzsly/laptop-deal-checker/actions/workflows/ci.yml/badge.svg)](https://github.com/1tzsly/laptop-deal-checker/actions/workflows/ci.yml)

Paste a used gaming laptop ad from Morocco and get a verdict (`good deal`, `fair`,
`poor value` or `overpriced`) with every number behind it. When there is nothing
solid to compare with, it says `not enough data`.

Gaming laptops only. There is no scraper and no web page: you save search pages
yourself and the tool reads the files.

![Median used asking price by GPU, and verdict counts, for the pages saved on 23 December 2026](docs/images/snapshot-2026-12-23.png)

> **Read this before you trust a verdict**
>
> - **The shop prices are a small snapshot.** They were read from four Moroccan shop websites
>   on 23 December 2026. Some new-laptop prices rest on a single offer.
> - **Most ads get `not enough data`.** That was the result for 247 of the 291 gaming laptops
>   on the saved pages. Only 12 got a used-price verdict, all of them `rough` (matched by CPU
>   family, not by the same CPU). The other 32 verdicts rest only on the shop prices.
> - **Accuracy was not measured on unseen ads.** How often the tool misreads a new ad is unknown.
> - **The data is from 23 December 2026.** Prices change after that day.

## Quick start

The tool needs Python 3.12 and nothing else.

```bash
git clone https://github.com/1tzsly/laptop-deal-checker.git
cd laptop-deal-checker
python -m src.cli check --market tests/fixtures --price 9500 --condition "Très bon" \
  "MSI Katana 15 gamer, i7-12650H, RTX 4060 8 Go, 32 Go RAM, 1 To SSD"
```

```text
VERDICT: GOOD DEAL
  - Adjusted price 6,749 DH is below the cheapest quarter of comparable used ads (Q1 8,612 DH).
  - No local new price on file for this model and GPU.

Asking price        9,500 DH
RAM adjustment      -1,800 DH
Storage adjustment  -951 DH
Adjusted price      6,749 DH  (as if 16 GB RAM + 512 GB SSD)

Match level         model+gpu+cpu (model+gpu+cpu: 6, gpu+cpu: 6, gpu+cpu family: 6)
Used median         8,774 DH
IQR range           8,612 to 8,975 DH
Compared ads        6 (2 shop, 4 private)
New price           not on file for this model and GPU

Specs read from the ad
  brand             MSI
  ...
Unknown specs       gpu_wattage, screen_size, screen_resolution, screen_hz
```

That example compares against the synthetic test pages. For real use, save Avito
search pages as HTML into `data/raw/` (git ignores them) and drop `--market`.

| Command | What it does |
| --- | --- |
| `python -m src.cli check` | Judges one ad: as an argument, with `--file ad.txt`, or pasted on standard input |
| `python -m src.cli pages data/raw` | Judges every ad in saved pages; add `--details` for full reports |
| `python -m src.cli summary` | Counts kept ads, rejected ads by reason, and how often each spec was found |

`check` and `pages` accept `--json`. If `check` finds no single clear price in the
text, it asks for `--price` instead of picking one.

## Tech stack

| Part | Tools |
| --- | --- |
| Reading, cleaning, comparing, command line | Python 3.12, standard library only |
| The same cleaning and statistics in Spark, for practice | PySpark 4 |
| Storage | PostgreSQL 16 |
| Orchestration | Apache Airflow 3, one hourly DAG |
| Local environment | Docker Compose |
| Quality | pytest, Ruff, mypy (strict), GitHub Actions |

Only the first row is needed to judge an ad. The rest is optional.

## How it works

```mermaid
flowchart LR
    pages["Saved search pages<br/>data/raw/*.html"] --> source["AdSource<br/>reads __NEXT_DATA__"]
    paste["Pasted ad"] --> extract
    source --> extract["Normalise text<br/>and extract specs"]
    extract --> filters["Filter and<br/>remove reposts"]
    labels["Hand-labelled ads"] --> eval["Evaluation<br/>src/eval"]
    extract --> eval
    filters --> compare["Comparison engine<br/>src/compare"]
    prices["Shop prices<br/>data/reference/*.csv"] --> compare
    compare --> verdict["CLI verdict"]
    filters --> spark["PySpark<br/>src/spark"]
    spark -. "same statistics,<br/>checked by a test" .- compare
    source --> airflow["Airflow DAG"]
    airflow --> postgres[("PostgreSQL<br/>raw_ads, clean_ads,<br/>price_history, price_stats")]
```

**Reading.** Only the id, title, description, price, city, date, condition and
shop/private flag leave a page. Phone numbers, emails and links typed inside an ad are
masked. If Avito changes its page layout, the reader stops and names the missing path.

**Extracting.** Text in French, Arabic, Darija and English is normalised first. A value
the ad does not state is `"unknown"`. If the title and description disagree, the value
is also `"unknown"` and the conflict is reported. `data/reference/model_specs.csv` fills
a gap only for model codes that exist in a single configuration.

**Condition.** The seller's own grade is used unless the text clearly disagrees. A dead battery
makes the laptop `damaged`. A battery under 80% health, or described as weak, caps the grade at
`good`.

**Missing CPUs.** `data/reference/model_cpus.csv` lists the CPUs makers sold with a model and
GPU, with a link to the maker's page for every row. If the maker's complete list
(`full_list` is `yes`) has one CPU, it is filled in and tagged `cpu_source: table`. Otherwise
the possible CPUs are shown as `Likely CPU`, narrowed by what the ad does say ("i7" rules out
the i5). A likely CPU never replaces the ad's own words and is never used to match ads. No row
qualifies for filling in yet: most sources are spec sheets of single configurations, which
cannot prove that no other CPU was sold.

**Filtering.** Rejected ads are counted by reason: accessories, non-gaming laptops,
wanted ads, missing or fake prices, monthly instalments, several laptops in one ad,
bundles, things that are not laptops, and duplicates.

**Comparing.**

1. New and sealed laptops never enter the used market. Shop and private ads are compared
   together and counted separately.
2. Prices are adjusted to 16 GB RAM and a 512 GB SSD, by no more than the shop cost of
   the difference.
3. Matching starts with the same model, GPU and CPU in similar condition. With fewer than
   5 such ads it widens to the same GPU and CPU. With fewer than 5 again it widens to the
   same GPU and CPU family and generation (for example any 12th-generation i7, or any
   Ryzen 7 7000 series). A verdict from that third level is marked `rough`. With fewer than
   5 even there, the used market gives no verdict.
4. Below the first quartile is a `good deal`, above the third is `overpriced`, and
   anything between is `fair`.
5. New prices can override that. Asking as much as a new one is `overpriced`. Asking less
   than 20% below new is `poor value`. This check runs even without used ads to compare.

An ad is never compared with itself or its own repost. The thresholds are in
`config/settings.json`.

## Your own data

**Shop prices.** `data/reference/` holds prices read on 23 December 2026 from
pcportable.ma, lestoreinformatique.ma, gamerstoremaroc.com and ultrapc.ma, with a link for
each row. Only offers listed as in stock were kept. Second-hand laptops were left out, and
so were those Le Store and Gamer Store do not describe as new. Each laptop row is one shop's
offer for a model, CPU and GPU, with 16 GB of RAM where the shop had it. To update the
files, replace the rows. Model, CPU and GPU must be spelled as the reports spell them. A
shop name starting with `SAMPLE` makes reports print a caution line.

- `data/reference/new_laptop_prices.csv`: `model,cpu,gpu,ram_gb,storage_gb,price_dh,shop,date,url`
- `data/reference/ram_ssd_prices.csv`: `component,capacity_gb,price_dh,shop,date,url`

**Labelled ads.** Create an empty label file from your saved pages, fill it in by hand,
then score the extractors:

```bash
python -m src.eval.evaluate --template 200 --pages data/raw --out data/labeled/my_ads.json
```

```bash
python -m src.eval.evaluate data/labeled/my_ads.json --errors
```

Add `--rows 51-100` to score only those ads, in file order. That lets you keep some labelled
ads aside and check fixes against ads that did not guide them.

To measure accuracy on unseen ads, save new pages into `data/new/` (git ignores them) and
point `--pages` there. `--out` writes UTF-8 and refuses to replace an existing file, so it
works in Windows PowerShell, where `>` would not.

Write `"unknown"` when the ad does not state a value, and leave `null` for anything you
did not check. For each field the script prints:

- **accuracy**: right answers over all labelled ads, including a correct `"unknown"`
- **precision**: of the values it extracted, how many are right
- **recall**: of the values the ads state, how many it found
- **guessed**: values it gave although the ad says nothing

CSV files work too, with one column per field. Git ignores everything in `data/labeled/`
except the sample.

## PySpark

```bash
pip install -r requirements-full.txt
```

```bash
python -m src.spark data/raw
```

Spark needs Java 17 or 21. Removing duplicates and computing quartiles are written in
Spark; the text rules are the Python functions, run as a UDF, so there is one set of rules
to maintain. `tests/test_spark.py` checks that both versions agree exactly.

## PostgreSQL and Airflow

```bash
cp .env.example .env
```

Change the password in `.env`, then:

```bash
docker compose up -d
```

Airflow runs at <http://localhost:8080>. The user is `admin`, and the password is
generated on first start:

```bash
docker compose exec airflow cat /opt/airflow/simple_auth_manager_passwords.json.generated
```

The `process_saved_pages` DAG runs every hour, or when you trigger it. It loads the pages
in `data/raw/` that it has not seen before, then rebuilds `clean_ads` and `price_stats`. A
page it cannot read does not block the others, but the run is marked as failed.

`price_history` keeps one price per ad and per day. The day is when the page was loaded,
not when you saved it, so keep Docker running and add pages on the day you save them.
The `gpu_price_trend` view gives the median asking price of used ads for each GPU and day,
with the change since the previous day on file. A median of very few ads says little, so
read it next to `ad_count`.

```bash
docker compose exec postgres psql -U laptop -c "SELECT * FROM price_stats ORDER BY ad_count DESC LIMIT 10"
```

To see which GPU and CPU pairs still have fewer than 5 used ads:

```bash
docker compose exec postgres psql -U laptop -c "SELECT gpu, cpu, count(*) AS used_ads FROM clean_ads WHERE condition <> 'new' AND gpu <> 'unknown' AND cpu <> 'unknown' GROUP BY gpu, cpu ORDER BY used_ads DESC"
```

This setup is for one computer: both ports listen on localhost only, and Airflow runs in
its single-container `standalone` mode.

## Pictures and dashboards

The picture at the top shows one day of saved pages, so it has no trend. It was drawn with
matplotlib, not with a dashboard tool:

```bash
pip install matplotlib
python -m src.cli pages data/raw --json > snapshot.json
python docs/snapshot_chart.py snapshot.json 2026-12-23
```

In Windows PowerShell 5, run `cmd /c "python -m src.cli pages data/raw --json > snapshot.json"`
for the second line, so that the file stays UTF-8.

For a Power BI version, export the `gpu_price_trend` view once it holds two or more dates:

```bash
docker compose exec postgres psql -U laptop -c "\copy (SELECT * FROM gpu_price_trend) TO '/tmp/gpu_price_trend.csv' CSV HEADER"
docker compose cp postgres:/tmp/gpu_price_trend.csv .
```

In Power BI Desktop, choose **Get data > Text/CSV** and pick the file. Add a line chart with
`seen_on` on the X axis, `median_price` on the Y axis and `gpu` as the legend, and put
`ad_count` in the tooltips.

## Tests

```bash
pip install -r requirements-dev.txt
```

```bash
pytest
```

Tests for Spark, Airflow and PostgreSQL are skipped when those are missing. The database
tests need `TEST_DATABASE_URL` and drop the project's tables there, so give them an empty
database. GitHub Actions runs all of them on every push.

## Limits

- **One date.** All 14 pages were saved on 23 December 2026. They show the ads online that
  day, some of them posted much earlier.
- **Asking prices, not sale prices.** Ads show what sellers hope for. Real sale prices are
  usually lower.
- **New prices are rough.** Few offers stand behind each one, and the RAM and storage of the
  shop's laptop are not adjusted for, so a model sold only with 32 GB looks dearer. Le Store
  sells both new and second-hand laptops, and "new" is its own description.
- **RAM and SSD prices are thin.** One or two offers per size, DDR4 and DDR5 mixed. The only
  16 GB stick is a DDR5 one. A shop also listed a 16 GB DDR4 stick at 399 DH, half the price
  of an 8 GB one. It is left out as a likely out-of-date listing.
- **Data collection.** Pages are saved by hand from a browser. Whether Avito's terms allow
  this use has not been confirmed. Check them before collecting more or publishing results.
- **Too few ads.** The 14 pages hold 465 listings, of which 205 are used gaming laptops. Only
  one GPU and CPU pair among them reaches 5 ads, and an ad is never compared with itself, so
  none of them gets a used-price verdict from the same CPU. The CPU family level gives 12 of
  them a rough one. Expect `not enough data` for most ads until you have saved many more pages.
- **Rough verdicts are loose.** One family and generation covers CPUs of quite different
  speed (an i7-1255U and an i7-12700H, for instance), and AMD's series number does not
  always mean one architecture. Read them as a hint.
- **Accuracy was not measured on unseen ads.** 50 real ads were labelled by hand, but they
  were also used to find and fix mistakes, so their score is not an accuracy figure. The 24
  sample labels in the repository are invented ads. For a real figure, label ads from newly
  saved pages.
- **PySpark is here for Big Data practice.** A few hundred ads do not need it, and plain
  Python is faster at this size.

## Privacy

Saved pages contain sellers' names and phone numbers. `.gitignore` blocks every HTML file
except the synthetic test pages, everything in `data/raw/`, local labels, and database
dumps. CI fails if a saved page is ever committed.
