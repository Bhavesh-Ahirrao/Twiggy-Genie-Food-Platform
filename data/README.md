# Data Directory

During initial project inspection, the workspace (`c:\Users\Bhavesh\OneDrive\Desktop\accijob`) was empty. No restaurant dataset or 40 sample intents file was present yet.

## Where to place supplied files

Put the original AccioJob-supplied files in `data/raw/`:
- Restaurant & menu dataset (e.g., `restaurants.json`, `menus.csv`, or whatever format was provided).
- Supplied 40 sample intents file (e.g., `sample_intents.json` / `.csv` / `.md`).

Do **not** modify original files in `data/raw/`; Phase 1's ETL/seeder script will normalize them into `data/processed/` and load them idempotently into PostgreSQL.

## If you want a realistic temporary dataset

If you prefer not to supply external files right away, let us know and we can generate a rich Indian food-delivery dataset in `data/raw/` (covering vegetarian, non-vegetarian, Jain, and eggetarian dishes, common allergens like peanuts/dairy/gluten/shellfish/soy/egg/tree nuts, closed restaurants, spicy variants, and malicious prompt-injection test strings embedded inside a couple of restaurant/menu descriptions) clearly marked as synthetic seed data.
