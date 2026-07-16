# Stockroom — Inventory Management Web App

A self-contained Flask + SQLite web app for tracking inventory: items, categories,
stock levels, reorder alerts, and stock movement history.

## Features

- **Dashboard** — total items, total units, total stock value, and a live reorder-alert count
- **Inventory list** — search by name/SKU, filter by category or stock level, sort, and inline +/- stock adjustment
- **Item records** — SKU, name, category, quantity, reorder level, unit price, supplier, bin/shelf location
- **Low-stock alerts** — automatically flagged whenever quantity drops to or below the reorder level
- **Stock activity log** — every quantity change (manual edit or +/- adjustment) is recorded with a timestamp
- **Categories** — create/delete categories; deleting one just uncategorizes its items (nothing is lost)

## Setup

```bash
cd inventory-app
python3 -m venv venv          # optional but recommended
source venv/bin/activate
pip install -r requirements.txt
python app.py
```

Then open **http://localhost:5000** in your browser.

A small starter catalog (5 sample items across 4 categories) is seeded automatically
the first time you run the app, so the UI isn't empty. The data lives in
`inventory.db` (SQLite) in the project folder — delete that file to reset everything.

## Project structure

```
inventory-app/
├── app.py                  # Flask routes + SQLite logic
├── requirements.txt
├── inventory.db             # created on first run
├── templates/
│   ├── base.html            # sidebar shell + flash messages
│   ├── dashboard.html       # stats, reorder alerts, activity feed
│   ├── items.html           # searchable/filterable inventory table
│   ├── item_form.html       # add / edit item
│   └── categories.html      # manage categories
└── static/
    ├── css/style.css
    └── js/main.js            # AJAX stock +/- buttons
```

## Notes

- Quantity, reorder level, and price are validated server-side; invalid input
  re-renders the form with inline error messages instead of losing your data.
- The +/- buttons on the inventory table adjust stock instantly via a small
  AJAX call and log the change — no page reload needed.
- SKUs must be unique; the form will tell you if one's already taken.
