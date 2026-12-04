# Y-Factor

Explore Finnish open data through Business IDs (*Y-tunnus*).

Version 0.2 (2026) rewrites the 2015 scripts in [`Villen/`](Villen/) for Python 3
and the current PRH open data API (YTJ v3). The old scripts are kept as they were.
Their APIs (OpenAhjo, PRH BIS v1) no longer exist.

## Install

```sh
uv sync                 # or: pip install -e '.[parquet]'
```

## Use

```sh
# Validate Business IDs (check digit, six-digit and FI VAT forms accepted)
uv run yfactor check 0118647-6 6386280-2

# Find valid Business IDs in text or CSV files
uv run yfactor extract decision.txt Villen/ahjo-output-20-clean-test.csv

# Fetch company data from YTJ
uv run yfactor lookup 0118647-6 2427671-4
uv run yfactor lookup --csv Villen/ahjo-output-20-clean-test.csv --column y-tunnus \
    -o data/companies.csv --cache-dir data/raw/ytj
uv run yfactor lookup --csv ids.csv -o companies.parquet --lang en

# Business IDs in City of Helsinki decisions (paatokset.hel.fi, 2017-)
uv run yfactor decisions --since 2026-01-01 -o mentions.csv
uv run yfactor decisions --business-id 2382073-0
uv run yfactor decisions --since 2026-01-01 --per decision -o decisions.parquet

# ...and the companies behind them
uv run yfactor lookup --csv mentions.csv --column business_id -o companies.csv
```

`lookup` writes one row per unique ID, with the same columns every time.
`found` is `False` when YTJ has no record of the ID: private traders are left out of
the open data, and so are some IDs that have been withdrawn.
Invalid IDs are reported on stderr and skipped.

Columns: `business_id`, `found`, `name`, `company_form`, `main_business_line_code`,
`main_business_line`, `status`, `trade_register_status`, `registration_date`, `end_date`,
`street_address`, `street_postcode`, `street_city`, `postal_address`, `postal_postcode`,
`postal_city`, `care_of`, `website`, `last_modified`.

`decisions` finds decisions that contain the phrase "y-tunnus" (or `--text`, or
`--business-id`) and extracts every valid Business ID from the decision text.
By default it writes one row per Business ID per decision (`business_id`, `decision_id`,
`issue_id`, `meeting_date`, `subject`, `organization`, `top_category`, `category`, `url`).
`--per decision` writes one row per decision with `business_ids` and
`invalid_business_ids` (IDs whose check digit is wrong) as space-separated lists.
The City of Helsinki's own ID, 0201256-6, is left out of mention rows unless
`--include-city` is given.

> **Note.** Helsinki has had no documented open API for decisions since OpenAhjo closed.
> `decisions` uses the search service behind the paatokset.hel.fi search page
> (`paatokset-elastic-proxy.api.hel.ninja`), sending the same kind of queries the page does,
> one request a second by default. It is not a published API, it may change without notice
> and it has no stated terms of use. Use it for experiments, and ask the city before
> publishing data gathered with it.

The clients wait between requests (`--interval`, default 0.25 s), retries on HTTP 429
and 5xx, and with `--cache-dir` keeps each raw response as JSON for reruns.

## Develop

```sh
uv run pytest
uv run ruff check . && uv run ruff format --check .
```

Tests run offline against responses recorded from the API in `tests/fixtures/`.

## Data and licences

- Company data: [PRH open data, YTJ API v3](https://avoindata.prh.fi/en/info/swagger-ui),
  CC BY 4.0, © Finnish Patent and Registration Office.
- Decisions: [City of Helsinki, paatokset.hel.fi](https://paatokset.hel.fi/). Public documents;
  no open data licence stated for the search service (see the note above).

## Roadmap

1. **Done:** Python 3 port, YTJ v3, Business ID validation, CSV/Parquet output, tests, CI.
2. **Started:** City of Helsinki decisions (`yfactor decisions`).
   Next: combine sources in DuckDB by Business ID: purchases of Helsinki, Espoo and Vantaa,
   corporate tax data (Vero), financial statements (PRH XBRL API), public procurement.
   Scheduled refresh with GitHub Actions.
3. Company profile pages and analyses.

## Background (2015)

6th of June 2015

Why?

Experimenting what you can do with open data that has Finnish company ID’s (‘Y-tunnus’). Hoping to learn Python while doing so. Finnish company related open data sources include for example:

What data?

City of Helsinki decisions:
http://dev.hel.fi/apis/openahjo/

Finnish patent and registration office
http://avoindata.prh.fi/ytj.html

Public purchases of Helsinki metropolitan area cities
http://www.hri.fi/fi/dataset/helsingin-kaupungin-ostot 
http://www.hri.fi/fi/dataset/vantaan-kaupungin-ostot 
http://www.hri.fi/fi/dataset/espoon-kaupungin-ostot 

Paid taxes by companies from Finnish Tax Administraion
http://www.vero.fi/fi-FI/Avoin_data%2829357%29 

Food control related data from Helsinki
http://www.hri.fi/fi/dataset/elintarvikevalvonnan-piiriin-kuuluvat-elintarvikehuoneistot-helsingissa 

What does Y-Factor folder consist of?

Y-Factor - Villen -folder will initially have some very basic Python code to fetch data from various open data sources. These sources include City of Helsinki Open Ahjo (http://dev.hel.fi/apis/openahjo) and Finnish patent and registration office API (http://avoindata.prh.fi/index_en.html). In addition the folder will have CSV-files created by the  Python programs.

Working also with other (definitely more talented programmers…:) on this path of open data exploration and discovery. So more folders with useful code and other outputs hopefully in the future to be found here or linked to from here.

-Ville
