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
```

`lookup` writes one row per unique ID, with the same columns every time.
`found` is `False` when YTJ has no record of the ID: private traders are left out of
the open data, and so are some IDs that have been withdrawn.
Invalid IDs are reported on stderr and skipped.

Columns: `business_id`, `found`, `name`, `company_form`, `main_business_line_code`,
`main_business_line`, `status`, `trade_register_status`, `registration_date`, `end_date`,
`street_address`, `street_postcode`, `street_city`, `postal_address`, `postal_postcode`,
`postal_city`, `care_of`, `website`, `last_modified`.

The client waits between requests (`--interval`, default 0.25 s), retries on HTTP 429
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

## Roadmap

1. **Done:** Python 3 port, YTJ v3, Business ID validation, CSV/Parquet output, tests, CI.
2. Combine sources in DuckDB by Business ID: purchases of Helsinki, Espoo and Vantaa,
   corporate tax data (Vero), financial statements (PRH XBRL API), public procurement,
   City of Helsinki decisions. Scheduled refresh with GitHub Actions.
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
