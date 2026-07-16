import os
import sqlite3
from datetime import datetime
from flask import Flask, render_template, request, redirect, url_for, flash, jsonify, g

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
DB_PATH = os.path.join(BASE_DIR, "inventory.db")

app = Flask(__name__)
app.secret_key = "warehouse-manifest-dev-key"


# ---------------------------------------------------------------------------
# Database helpers
# ---------------------------------------------------------------------------

def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@app.teardown_appcontext
def close_db(exception=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    first_time = not os.path.exists(DB_PATH)
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS categories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT UNIQUE NOT NULL
        );

        CREATE TABLE IF NOT EXISTS items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sku TEXT UNIQUE NOT NULL,
            name TEXT NOT NULL,
            category_id INTEGER,
            quantity INTEGER NOT NULL DEFAULT 0,
            reorder_level INTEGER NOT NULL DEFAULT 0,
            unit_price REAL NOT NULL DEFAULT 0,
            supplier TEXT,
            location TEXT,
            updated_at TEXT NOT NULL,
            FOREIGN KEY (category_id) REFERENCES categories (id) ON DELETE SET NULL
        );

        CREATE TABLE IF NOT EXISTS stock_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            item_id INTEGER NOT NULL,
            change INTEGER NOT NULL,
            reason TEXT,
            created_at TEXT NOT NULL,
            FOREIGN KEY (item_id) REFERENCES items (id) ON DELETE CASCADE
        );
        """
    )
    db.commit()

    if first_time:
        # Seed with a small starter catalog so the app isn't empty on first run.
        cats = ["Hardware", "Electronics", "Packaging", "Office Supplies"]
        db.executemany("INSERT INTO categories (name) VALUES (?)", [(c,) for c in cats])
        db.commit()

        cat_rows = {row["name"]: row["id"] for row in db.execute("SELECT * FROM categories")}
        now = datetime.now().isoformat(timespec="seconds")
        seed_items = [
            ("HW-1001", "Hex Bolt M8x40", cat_rows["Hardware"], 420, 100, 0.12, "Fastener Co.", "A1-03", now),
            ("EL-2050", "USB-C Cable 1m", cat_rows["Electronics"], 38, 50, 3.40, "CableWorks", "B2-11", now),
            ("PK-3300", "Corrugated Box 12x12x12", cat_rows["Packaging"], 15, 40, 1.10, "BoxDepot", "C1-01", now),
            ("OF-4400", "Ballpoint Pen (Black)", cat_rows["Office Supplies"], 260, 100, 0.25, "StatioMart", "D4-02", now),
            ("EL-2075", "9V Battery", cat_rows["Electronics"], 8, 30, 1.75, "PowerCell Inc.", "B2-14", now),
        ]
        db.executemany(
            """INSERT INTO items (sku, name, category_id, quantity, reorder_level, unit_price, supplier, location, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            seed_items,
        )
        db.commit()
    db.close()


# ---------------------------------------------------------------------------
# Template filters
# ---------------------------------------------------------------------------

@app.template_filter("money")
def money_filter(value):
    try:
        return f"${value:,.2f}"
    except (TypeError, ValueError):
        return value


@app.template_filter("dtfmt")
def dtfmt_filter(value):
    try:
        dt = datetime.fromisoformat(value)
        return dt.strftime("%b %d, %Y  %H:%M")
    except (TypeError, ValueError):
        return value


# ---------------------------------------------------------------------------
# Routes: Dashboard
# ---------------------------------------------------------------------------

@app.route("/")
def dashboard():
    db = get_db()
    total_items = db.execute("SELECT COUNT(*) AS c FROM items").fetchone()["c"]
    total_units = db.execute("SELECT COALESCE(SUM(quantity),0) AS s FROM items").fetchone()["s"]
    total_value = db.execute(
        "SELECT COALESCE(SUM(quantity * unit_price),0) AS v FROM items"
    ).fetchone()["v"]
    low_stock = db.execute(
        """SELECT items.*, categories.name AS category_name
           FROM items LEFT JOIN categories ON items.category_id = categories.id
           WHERE quantity <= reorder_level
           ORDER BY (quantity * 1.0 / NULLIF(reorder_level,0)) ASC"""
    ).fetchall()
    recent_log = db.execute(
        """SELECT stock_log.*, items.name AS item_name, items.sku AS sku
           FROM stock_log JOIN items ON stock_log.item_id = items.id
           ORDER BY stock_log.created_at DESC, stock_log.id DESC LIMIT 8"""
    ).fetchall()
    category_count = db.execute("SELECT COUNT(*) AS c FROM categories").fetchone()["c"]

    return render_template(
        "dashboard.html",
        total_items=total_items,
        total_units=total_units,
        total_value=total_value,
        low_stock=low_stock,
        recent_log=recent_log,
        category_count=category_count,
    )


# ---------------------------------------------------------------------------
# Routes: Items
# ---------------------------------------------------------------------------

@app.route("/items")
def items():
    db = get_db()
    q = request.args.get("q", "").strip()
    category_id = request.args.get("category", "")
    stock_filter = request.args.get("stock", "")
    sort = request.args.get("sort", "name")

    sql = """SELECT items.*, categories.name AS category_name
              FROM items LEFT JOIN categories ON items.category_id = categories.id
              WHERE 1=1"""
    params = []

    if q:
        sql += " AND (items.name LIKE ? OR items.sku LIKE ?)"
        params += [f"%{q}%", f"%{q}%"]

    if category_id:
        sql += " AND items.category_id = ?"
        params.append(category_id)

    if stock_filter == "low":
        sql += " AND items.quantity <= items.reorder_level"
    elif stock_filter == "out":
        sql += " AND items.quantity = 0"

    sort_map = {
        "name": "items.name ASC",
        "sku": "items.sku ASC",
        "qty_asc": "items.quantity ASC",
        "qty_desc": "items.quantity DESC",
        "value_desc": "(items.quantity * items.unit_price) DESC",
    }
    sql += " ORDER BY " + sort_map.get(sort, "items.name ASC")

    rows = db.execute(sql, params).fetchall()
    categories = db.execute("SELECT * FROM categories ORDER BY name").fetchall()

    return render_template(
        "items.html",
        items=rows,
        categories=categories,
        q=q,
        category_id=category_id,
        stock_filter=stock_filter,
        sort=sort,
    ) 


@app.route("/items/new", methods=["GET", "POST"])
def new_item():
    db = get_db()
    categories = db.execute("SELECT * FROM categories ORDER BY name").fetchall()

    if request.method == "POST":
        form = request.form
        errors = []
        sku = form.get("sku", "").strip().upper()
        name = form.get("name", "").strip()

        if not sku:
            errors.append("SKU is required.")
        if not name:
            errors.append("Item name is required.")
        try:
            quantity = int(form.get("quantity", 0))
        except ValueError:
            errors.append("Quantity must be a whole number.")
            quantity = 0
        try:
            reorder_level = int(form.get("reorder_level", 0))
        except ValueError:
            errors.append("Reorder level must be a whole number.")
            reorder_level = 0
        try:
            unit_price = float(form.get("unit_price", 0))
        except ValueError:
            errors.append("Unit price must be a number.")
            unit_price = 0.0

        if sku:
            existing = db.execute("SELECT id FROM items WHERE sku = ?", (sku,)).fetchone()
            if existing:
                errors.append(f"SKU '{sku}' already exists.")

        if errors:
            for e in errors:
                flash(e, "error")
            return render_template("item_form.html", categories=categories, item=form, mode="new")

        category_id = form.get("category_id") or None
        now = datetime.now().isoformat(timespec="seconds")
        db.execute(
            """INSERT INTO items (sku, name, category_id, quantity, reorder_level, unit_price, supplier, location, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (sku, name, category_id, quantity, reorder_level, unit_price,
             form.get("supplier", "").strip(), form.get("location", "").strip(), now),
        )
        db.commit()
        flash(f"Item '{name}' added to inventory.", "success")
        return redirect(url_for("items"))

    return render_template("item_form.html", categories=categories, item=None, mode="new")


@app.route("/items/<int:item_id>/edit", methods=["GET", "POST"])
def edit_item(item_id):
    db = get_db()
    categories = db.execute("SELECT * FROM categories ORDER BY name").fetchall()
    item = db.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()

    if item is None:
        flash("That item could not be found.", "error")
        return redirect(url_for("items"))

    if request.method == "POST":
        form = request.form
        errors = []
        sku = form.get("sku", "").strip().upper()
        name = form.get("name", "").strip()

        if not sku:
            errors.append("SKU is required.")
        if not name:
            errors.append("Item name is required.")
        try:
            quantity = int(form.get("quantity", 0))
        except ValueError:
            errors.append("Quantity must be a whole number.")
            quantity = 0
        try:
            reorder_level = int(form.get("reorder_level", 0))
        except ValueError:
            errors.append("Reorder level must be a whole number.")
            reorder_level = 0
        try:
            unit_price = float(form.get("unit_price", 0))
        except ValueError:
            errors.append("Unit price must be a number.")
            unit_price = 0.0

        if sku:
            dupe = db.execute("SELECT id FROM items WHERE sku = ? AND id != ?", (sku, item_id)).fetchone()
            if dupe:
                errors.append(f"SKU '{sku}' is already used by another item.")

        if errors:
            for e in errors:
                flash(e, "error")
            merged = dict(item)
            merged.update(form)
            return render_template("item_form.html", categories=categories, item=merged, mode="edit", item_id=item_id)

        category_id = form.get("category_id") or None
        now = datetime.now().isoformat(timespec="seconds")

        old_qty = item["quantity"]
        db.execute(
            """UPDATE items SET sku=?, name=?, category_id=?, quantity=?, reorder_level=?,
               unit_price=?, supplier=?, location=?, updated_at=? WHERE id=?""",
            (sku, name, category_id, quantity, reorder_level, unit_price,
             form.get("supplier", "").strip(), form.get("location", "").strip(), now, item_id),
        )
        if quantity != old_qty:
            db.execute(
                "INSERT INTO stock_log (item_id, change, reason, created_at) VALUES (?, ?, ?, ?)",
                (item_id, quantity - old_qty, "Manual edit", now),
            )
        db.commit()
        flash(f"Item '{name}' updated.", "success")
        return redirect(url_for("items"))

    return render_template("item_form.html", categories=categories, item=item, mode="edit", item_id=item_id)


@app.route("/items/<int:item_id>/delete", methods=["POST"])
def delete_item(item_id):
    db = get_db()
    item = db.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
    if item is None:
        flash("That item could not be found.", "error")
    else:
        db.execute("DELETE FROM items WHERE id = ?", (item_id,))
        db.commit()
        flash(f"Item '{item['name']}' removed from inventory.", "success")
    return redirect(url_for("items"))


@app.route("/items/<int:item_id>/adjust", methods=["POST"])
def adjust_stock(item_id):
    db = get_db()
    item = db.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
    if item is None:
        return jsonify({"ok": False, "error": "Item not found"}), 404

    try:
        delta = int(request.form.get("delta", 0))
    except ValueError:
        delta = 0

    new_qty = max(0, item["quantity"] + delta)
    actual_delta = new_qty - item["quantity"]
    now = datetime.now().isoformat(timespec="seconds")

    db.execute("UPDATE items SET quantity=?, updated_at=? WHERE id=?", (new_qty, now, item_id))
    if actual_delta != 0:
        reason = "Stock received" if actual_delta > 0 else "Stock removed"
        db.execute(
            "INSERT INTO stock_log (item_id, change, reason, created_at) VALUES (?, ?, ?, ?)",
            (item_id, actual_delta, reason, now),
        )
    db.commit()

    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return jsonify({
            "ok": True,
            "quantity": new_qty,
            "low_stock": new_qty <= item["reorder_level"],
        })
    return redirect(url_for("items"))


# ---------------------------------------------------------------------------
# Routes: Categories
# ---------------------------------------------------------------------------

@app.route("/categories", methods=["GET", "POST"])
def categories():
    db = get_db()
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        if not name:
            flash("Category name is required.", "error")
        else:
            try:
                db.execute("INSERT INTO categories (name) VALUES (?)", (name,))
                db.commit()
                flash(f"Category '{name}' created.", "success")
            except sqlite3.IntegrityError:
                flash(f"Category '{name}' already exists.", "error")
        return redirect(url_for("categories"))

    rows = db.execute(
        """SELECT categories.*, COUNT(items.id) AS item_count
           FROM categories LEFT JOIN items ON items.category_id = categories.id
           GROUP BY categories.id ORDER BY categories.name"""
    ).fetchall()
    return render_template("categories.html", categories=rows)


@app.route("/categories/<int:category_id>/delete", methods=["POST"])
def delete_category(category_id):
    db = get_db()
    cat = db.execute("SELECT * FROM categories WHERE id = ?", (category_id,)).fetchone()
    if cat is None:
        flash("That category could not be found.", "error")
    else:
        db.execute("DELETE FROM categories WHERE id = ?", (category_id,))
        db.commit()
        flash(f"Category '{cat['name']}' deleted. Its items are now uncategorized.", "success")
    return redirect(url_for("categories"))


if __name__ == "__main__":
    init_db()
    app.run(debug=True, host="0.0.0.0", port=5000)
else:
    init_db()
