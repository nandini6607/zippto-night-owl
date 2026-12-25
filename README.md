# Zippto Night Owl analysis

Reproducible analysis for the 16-week Zippto dataset. Source customer-level data is not stored in this repository.

## Run locally

1. Download the dataset ZIP from the link in the brief and extract it beside this folder as `../zippto_data/`.
2. Install Python requirements: `py -3 -m pip install -r requirements.txt`.
3. Run `py -3 analysis.py` from this folder. It writes `results.json`, `dashboard_data.js`, `clean_delivered.csv` and `clean_refunds.csv`.
4. Serve the dashboard with `py -3 -m http.server 8000` and open `http://localhost:8000/dashboard.html`.
5. `queries.sql` contains the DuckDB query equivalents. The cleaned staging CSVs are local-only and ignored by Git.

The report is [`report.md`](report.md) (published as `report.html` on Pages); the one-page CFO memo is [`memo.md`](memo.md) (published as `memo.html`). The workflow in `.github/workflows/pages.yml` deploys the dashboard and report when the `main` branch is pushed.

