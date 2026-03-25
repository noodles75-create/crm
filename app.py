import os
import sqlite3
from datetime import datetime
from flask import Flask, render_template, request, redirect, url_for, flash, jsonify, g

app = Flask(__name__)
app.secret_key = os.urandom(24)
DATABASE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "crm.db")


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DATABASE)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@app.teardown_appcontext
def close_db(exception):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    db = sqlite3.connect(DATABASE)
    db.execute("PRAGMA foreign_keys = ON")
    db.executescript("""
        CREATE TABLE IF NOT EXISTS companies (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            industry TEXT,
            website TEXT,
            phone TEXT,
            email TEXT,
            address TEXT,
            notes TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS contacts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            first_name TEXT NOT NULL,
            last_name TEXT NOT NULL,
            email TEXT,
            phone TEXT,
            role TEXT,
            company_id INTEGER,
            notes TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (company_id) REFERENCES companies(id) ON DELETE SET NULL
        );

        CREATE TABLE IF NOT EXISTS deals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            value REAL DEFAULT 0,
            stage TEXT DEFAULT 'lead',
            contact_id INTEGER,
            company_id INTEGER,
            expected_close_date TEXT,
            notes TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (contact_id) REFERENCES contacts(id) ON DELETE SET NULL,
            FOREIGN KEY (company_id) REFERENCES companies(id) ON DELETE SET NULL
        );

        CREATE TABLE IF NOT EXISTS activities (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            type TEXT NOT NULL,
            subject TEXT NOT NULL,
            description TEXT,
            contact_id INTEGER,
            deal_id INTEGER,
            due_date TEXT,
            completed INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (contact_id) REFERENCES contacts(id) ON DELETE SET NULL,
            FOREIGN KEY (deal_id) REFERENCES deals(id) ON DELETE SET NULL
        );
    """)
    db.close()


# --- Dashboard ---

@app.route("/")
def dashboard():
    db = get_db()
    stats = {
        "contacts": db.execute("SELECT COUNT(*) FROM contacts").fetchone()[0],
        "companies": db.execute("SELECT COUNT(*) FROM companies").fetchone()[0],
        "deals_open": db.execute(
            "SELECT COUNT(*) FROM deals WHERE stage NOT IN ('won','lost')"
        ).fetchone()[0],
        "deals_value": db.execute(
            "SELECT COALESCE(SUM(value),0) FROM deals WHERE stage NOT IN ('won','lost')"
        ).fetchone()[0],
        "activities_pending": db.execute(
            "SELECT COUNT(*) FROM activities WHERE completed = 0"
        ).fetchone()[0],
    }
    recent_deals = db.execute(
        "SELECT d.*, c.name as company_name FROM deals d "
        "LEFT JOIN companies c ON d.company_id = c.id "
        "ORDER BY d.created_at DESC LIMIT 5"
    ).fetchall()
    recent_activities = db.execute(
        "SELECT a.*, ct.first_name, ct.last_name FROM activities a "
        "LEFT JOIN contacts ct ON a.contact_id = ct.id "
        "WHERE a.completed = 0 ORDER BY a.due_date ASC LIMIT 5"
    ).fetchall()
    pipeline = {}
    for stage in ["lead", "qualified", "proposal", "negotiation", "won", "lost"]:
        row = db.execute(
            "SELECT COUNT(*) as cnt, COALESCE(SUM(value),0) as total "
            "FROM deals WHERE stage = ?",
            (stage,),
        ).fetchone()
        pipeline[stage] = {"count": row["cnt"], "total": row["total"]}
    return render_template(
        "dashboard.html",
        stats=stats,
        recent_deals=recent_deals,
        recent_activities=recent_activities,
        pipeline=pipeline,
    )


# --- Companies ---

@app.route("/companies")
def companies_list():
    db = get_db()
    q = request.args.get("q", "")
    if q:
        companies = db.execute(
            "SELECT * FROM companies WHERE name LIKE ? OR industry LIKE ? "
            "ORDER BY name",
            (f"%{q}%", f"%{q}%"),
        ).fetchall()
    else:
        companies = db.execute("SELECT * FROM companies ORDER BY name").fetchall()
    return render_template("companies.html", companies=companies, q=q)


@app.route("/companies/new", methods=["GET", "POST"])
def company_new():
    if request.method == "POST":
        db = get_db()
        db.execute(
            "INSERT INTO companies (name, industry, website, phone, email, address, notes) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                request.form["name"],
                request.form.get("industry", ""),
                request.form.get("website", ""),
                request.form.get("phone", ""),
                request.form.get("email", ""),
                request.form.get("address", ""),
                request.form.get("notes", ""),
            ),
        )
        db.commit()
        flash("Azienda creata con successo!", "success")
        return redirect(url_for("companies_list"))
    return render_template("company_form.html", company=None)


@app.route("/companies/<int:id>")
def company_detail(id):
    db = get_db()
    company = db.execute("SELECT * FROM companies WHERE id = ?", (id,)).fetchone()
    if not company:
        flash("Azienda non trovata.", "danger")
        return redirect(url_for("companies_list"))
    contacts = db.execute(
        "SELECT * FROM contacts WHERE company_id = ? ORDER BY last_name", (id,)
    ).fetchall()
    deals = db.execute(
        "SELECT * FROM deals WHERE company_id = ? ORDER BY created_at DESC", (id,)
    ).fetchall()
    return render_template(
        "company_detail.html", company=company, contacts=contacts, deals=deals
    )


@app.route("/companies/<int:id>/edit", methods=["GET", "POST"])
def company_edit(id):
    db = get_db()
    if request.method == "POST":
        db.execute(
            "UPDATE companies SET name=?, industry=?, website=?, phone=?, email=?, "
            "address=?, notes=?, updated_at=CURRENT_TIMESTAMP WHERE id=?",
            (
                request.form["name"],
                request.form.get("industry", ""),
                request.form.get("website", ""),
                request.form.get("phone", ""),
                request.form.get("email", ""),
                request.form.get("address", ""),
                request.form.get("notes", ""),
                id,
            ),
        )
        db.commit()
        flash("Azienda aggiornata!", "success")
        return redirect(url_for("company_detail", id=id))
    company = db.execute("SELECT * FROM companies WHERE id = ?", (id,)).fetchone()
    return render_template("company_form.html", company=company)


@app.route("/companies/<int:id>/delete", methods=["POST"])
def company_delete(id):
    db = get_db()
    db.execute("DELETE FROM companies WHERE id = ?", (id,))
    db.commit()
    flash("Azienda eliminata.", "warning")
    return redirect(url_for("companies_list"))


# --- Contacts ---

@app.route("/contacts")
def contacts_list():
    db = get_db()
    q = request.args.get("q", "")
    if q:
        contacts = db.execute(
            "SELECT ct.*, c.name as company_name FROM contacts ct "
            "LEFT JOIN companies c ON ct.company_id = c.id "
            "WHERE ct.first_name LIKE ? OR ct.last_name LIKE ? OR ct.email LIKE ? "
            "ORDER BY ct.last_name",
            (f"%{q}%", f"%{q}%", f"%{q}%"),
        ).fetchall()
    else:
        contacts = db.execute(
            "SELECT ct.*, c.name as company_name FROM contacts ct "
            "LEFT JOIN companies c ON ct.company_id = c.id ORDER BY ct.last_name"
        ).fetchall()
    return render_template("contacts.html", contacts=contacts, q=q)


@app.route("/contacts/new", methods=["GET", "POST"])
def contact_new():
    db = get_db()
    if request.method == "POST":
        company_id = request.form.get("company_id") or None
        db.execute(
            "INSERT INTO contacts (first_name, last_name, email, phone, role, company_id, notes) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                request.form["first_name"],
                request.form["last_name"],
                request.form.get("email", ""),
                request.form.get("phone", ""),
                request.form.get("role", ""),
                company_id,
                request.form.get("notes", ""),
            ),
        )
        db.commit()
        flash("Contatto creato con successo!", "success")
        return redirect(url_for("contacts_list"))
    companies = db.execute("SELECT id, name FROM companies ORDER BY name").fetchall()
    return render_template("contact_form.html", contact=None, companies=companies)


@app.route("/contacts/<int:id>")
def contact_detail(id):
    db = get_db()
    contact = db.execute(
        "SELECT ct.*, c.name as company_name FROM contacts ct "
        "LEFT JOIN companies c ON ct.company_id = c.id WHERE ct.id = ?",
        (id,),
    ).fetchone()
    if not contact:
        flash("Contatto non trovato.", "danger")
        return redirect(url_for("contacts_list"))
    deals = db.execute(
        "SELECT * FROM deals WHERE contact_id = ? ORDER BY created_at DESC", (id,)
    ).fetchall()
    activities = db.execute(
        "SELECT * FROM activities WHERE contact_id = ? ORDER BY created_at DESC", (id,)
    ).fetchall()
    return render_template(
        "contact_detail.html", contact=contact, deals=deals, activities=activities
    )


@app.route("/contacts/<int:id>/edit", methods=["GET", "POST"])
def contact_edit(id):
    db = get_db()
    if request.method == "POST":
        company_id = request.form.get("company_id") or None
        db.execute(
            "UPDATE contacts SET first_name=?, last_name=?, email=?, phone=?, role=?, "
            "company_id=?, notes=?, updated_at=CURRENT_TIMESTAMP WHERE id=?",
            (
                request.form["first_name"],
                request.form["last_name"],
                request.form.get("email", ""),
                request.form.get("phone", ""),
                request.form.get("role", ""),
                company_id,
                request.form.get("notes", ""),
                id,
            ),
        )
        db.commit()
        flash("Contatto aggiornato!", "success")
        return redirect(url_for("contact_detail", id=id))
    contact = db.execute("SELECT * FROM contacts WHERE id = ?", (id,)).fetchone()
    companies = db.execute("SELECT id, name FROM companies ORDER BY name").fetchall()
    return render_template("contact_form.html", contact=contact, companies=companies)


@app.route("/contacts/<int:id>/delete", methods=["POST"])
def contact_delete(id):
    db = get_db()
    db.execute("DELETE FROM contacts WHERE id = ?", (id,))
    db.commit()
    flash("Contatto eliminato.", "warning")
    return redirect(url_for("contacts_list"))


# --- Deals ---

@app.route("/deals")
def deals_list():
    db = get_db()
    stage = request.args.get("stage", "")
    q = request.args.get("q", "")
    query = (
        "SELECT d.*, c.name as company_name, ct.first_name, ct.last_name "
        "FROM deals d LEFT JOIN companies c ON d.company_id = c.id "
        "LEFT JOIN contacts ct ON d.contact_id = ct.id"
    )
    params = []
    conditions = []
    if stage:
        conditions.append("d.stage = ?")
        params.append(stage)
    if q:
        conditions.append("(d.title LIKE ? OR c.name LIKE ?)")
        params.extend([f"%{q}%", f"%{q}%"])
    if conditions:
        query += " WHERE " + " AND ".join(conditions)
    query += " ORDER BY d.created_at DESC"
    deals = db.execute(query, params).fetchall()
    return render_template("deals.html", deals=deals, stage=stage, q=q)


@app.route("/deals/new", methods=["GET", "POST"])
def deal_new():
    db = get_db()
    if request.method == "POST":
        contact_id = request.form.get("contact_id") or None
        company_id = request.form.get("company_id") or None
        db.execute(
            "INSERT INTO deals (title, value, stage, contact_id, company_id, "
            "expected_close_date, notes) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                request.form["title"],
                float(request.form.get("value", 0) or 0),
                request.form.get("stage", "lead"),
                contact_id,
                company_id,
                request.form.get("expected_close_date", ""),
                request.form.get("notes", ""),
            ),
        )
        db.commit()
        flash("Trattativa creata con successo!", "success")
        return redirect(url_for("deals_list"))
    contacts = db.execute(
        "SELECT id, first_name, last_name FROM contacts ORDER BY last_name"
    ).fetchall()
    companies = db.execute("SELECT id, name FROM companies ORDER BY name").fetchall()
    return render_template("deal_form.html", deal=None, contacts=contacts, companies=companies)


@app.route("/deals/<int:id>")
def deal_detail(id):
    db = get_db()
    deal = db.execute(
        "SELECT d.*, c.name as company_name, ct.first_name, ct.last_name "
        "FROM deals d LEFT JOIN companies c ON d.company_id = c.id "
        "LEFT JOIN contacts ct ON d.contact_id = ct.id WHERE d.id = ?",
        (id,),
    ).fetchone()
    if not deal:
        flash("Trattativa non trovata.", "danger")
        return redirect(url_for("deals_list"))
    activities = db.execute(
        "SELECT * FROM activities WHERE deal_id = ? ORDER BY created_at DESC", (id,)
    ).fetchall()
    return render_template("deal_detail.html", deal=deal, activities=activities)


@app.route("/deals/<int:id>/edit", methods=["GET", "POST"])
def deal_edit(id):
    db = get_db()
    if request.method == "POST":
        contact_id = request.form.get("contact_id") or None
        company_id = request.form.get("company_id") or None
        db.execute(
            "UPDATE deals SET title=?, value=?, stage=?, contact_id=?, company_id=?, "
            "expected_close_date=?, notes=?, updated_at=CURRENT_TIMESTAMP WHERE id=?",
            (
                request.form["title"],
                float(request.form.get("value", 0) or 0),
                request.form.get("stage", "lead"),
                contact_id,
                company_id,
                request.form.get("expected_close_date", ""),
                request.form.get("notes", ""),
                id,
            ),
        )
        db.commit()
        flash("Trattativa aggiornata!", "success")
        return redirect(url_for("deal_detail", id=id))
    deal = db.execute("SELECT * FROM deals WHERE id = ?", (id,)).fetchone()
    contacts = db.execute(
        "SELECT id, first_name, last_name FROM contacts ORDER BY last_name"
    ).fetchall()
    companies = db.execute("SELECT id, name FROM companies ORDER BY name").fetchall()
    return render_template("deal_form.html", deal=deal, contacts=contacts, companies=companies)


@app.route("/deals/<int:id>/delete", methods=["POST"])
def deal_delete(id):
    db = get_db()
    db.execute("DELETE FROM deals WHERE id = ?", (id,))
    db.commit()
    flash("Trattativa eliminata.", "warning")
    return redirect(url_for("deals_list"))


@app.route("/deals/<int:id>/stage", methods=["POST"])
def deal_update_stage(id):
    db = get_db()
    stage = request.form.get("stage", "lead")
    db.execute(
        "UPDATE deals SET stage=?, updated_at=CURRENT_TIMESTAMP WHERE id=?",
        (stage, id),
    )
    db.commit()
    return redirect(url_for("deal_detail", id=id))


# --- Activities ---

@app.route("/activities")
def activities_list():
    db = get_db()
    show = request.args.get("show", "pending")
    if show == "all":
        activities = db.execute(
            "SELECT a.*, ct.first_name, ct.last_name, d.title as deal_title "
            "FROM activities a LEFT JOIN contacts ct ON a.contact_id = ct.id "
            "LEFT JOIN deals d ON a.deal_id = d.id ORDER BY a.completed ASC, a.due_date ASC"
        ).fetchall()
    else:
        activities = db.execute(
            "SELECT a.*, ct.first_name, ct.last_name, d.title as deal_title "
            "FROM activities a LEFT JOIN contacts ct ON a.contact_id = ct.id "
            "LEFT JOIN deals d ON a.deal_id = d.id "
            "WHERE a.completed = 0 ORDER BY a.due_date ASC"
        ).fetchall()
    return render_template("activities.html", activities=activities, show=show)


@app.route("/activities/new", methods=["GET", "POST"])
def activity_new():
    db = get_db()
    if request.method == "POST":
        contact_id = request.form.get("contact_id") or None
        deal_id = request.form.get("deal_id") or None
        db.execute(
            "INSERT INTO activities (type, subject, description, contact_id, deal_id, due_date) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (
                request.form["type"],
                request.form["subject"],
                request.form.get("description", ""),
                contact_id,
                deal_id,
                request.form.get("due_date", ""),
            ),
        )
        db.commit()
        flash("Attività creata con successo!", "success")
        return redirect(url_for("activities_list"))
    contacts = db.execute(
        "SELECT id, first_name, last_name FROM contacts ORDER BY last_name"
    ).fetchall()
    deals = db.execute("SELECT id, title FROM deals ORDER BY title").fetchall()
    return render_template("activity_form.html", activity=None, contacts=contacts, deals=deals)


@app.route("/activities/<int:id>/toggle", methods=["POST"])
def activity_toggle(id):
    db = get_db()
    db.execute(
        "UPDATE activities SET completed = CASE WHEN completed = 0 THEN 1 ELSE 0 END WHERE id = ?",
        (id,),
    )
    db.commit()
    return redirect(request.referrer or url_for("activities_list"))


@app.route("/activities/<int:id>/delete", methods=["POST"])
def activity_delete(id):
    db = get_db()
    db.execute("DELETE FROM activities WHERE id = ?", (id,))
    db.commit()
    flash("Attività eliminata.", "warning")
    return redirect(url_for("activities_list"))


# --- API for pipeline board ---

@app.route("/api/deals/move", methods=["POST"])
def api_deal_move():
    data = request.get_json()
    db = get_db()
    db.execute(
        "UPDATE deals SET stage=?, updated_at=CURRENT_TIMESTAMP WHERE id=?",
        (data["stage"], data["id"]),
    )
    db.commit()
    return jsonify({"ok": True})


if __name__ == "__main__":
    init_db()
    app.run(debug=True, host="127.0.0.1", port=5000)
