"""
NTPC Equipment Inspection & Predictive Maintenance Portal
Flask + MySQL backend with a Random Forest maintenance-action model.

Workflow:
  Inspector records an inspection  ->  health score + per-parameter status
  -> abnormal inspection auto-creates a Fault Report + AI recommendation
  -> Maintenance Engineer updates the fault / logs maintenance work
  -> equipment status flows back to Active when the work is completed.
"""

import math
import os
from datetime import date, datetime
from functools import wraps

import MySQLdb
import MySQLdb.cursors
import pandas as pd
from flask import (Flask, abort, flash, jsonify, redirect, render_template,
                   request, session, url_for)
from flask_mysqldb import MySQL
from joblib import load
from werkzeug.utils import secure_filename

import config

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

app = Flask(__name__)
app.secret_key = config.SECRET_KEY
app.config["MYSQL_HOST"] = config.MYSQL_HOST
app.config["MYSQL_USER"] = config.MYSQL_USER
app.config["MYSQL_PASSWORD"] = config.MYSQL_PASSWORD
app.config["MYSQL_DB"] = config.MYSQL_DB
app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024  # 10 MB uploads

UPLOAD_DIR = os.path.join(BASE_DIR, "static", "uploads", "inspection_images")
os.makedirs(UPLOAD_DIR, exist_ok=True)
ALLOWED_IMAGE_EXT = {"png", "jpg", "jpeg", "gif", "webp"}

mysql = MySQL(app)

# ==========================================================
# Roles & navigation
# ==========================================================

ADMIN = "Admin"
INSPECTOR = "Inspector"
ENGINEER = "Maintenance Engineer"
MANAGER = "Plant Manager"
ALL_ROLES = (ADMIN, INSPECTOR, ENGINEER, MANAGER)

# (endpoint, label, bootstrap icon, roles allowed)
NAV_ITEMS = [
    ("dashboard", "Dashboard", "bi-speedometer2", ALL_ROLES),
    ("equipment", "Equipment", "bi-tools", ALL_ROLES),
    ("inspection", "New Inspection", "bi-clipboard-plus", (ADMIN, INSPECTOR)),
    ("inspections", "Inspection History", "bi-clipboard-data", ALL_ROLES),
    ("fault_reports", "Fault Reports", "bi-exclamation-triangle", ALL_ROLES),
    ("maintenance", "Maintenance History", "bi-calendar-check", ALL_ROLES),
    ("maintenance_prediction", "AI Prediction", "bi-cpu", ALL_ROLES),
    ("reports", "Reports & Analytics", "bi-bar-chart-line", (ADMIN, MANAGER)),
    ("users", "User Accounts", "bi-people", (ADMIN,)),
    ("profile", "My Profile", "bi-person-circle", ALL_ROLES),
]

# Which page highlights which sidebar entry
NAV_GROUPS = {
    "add_equipment": "equipment", "edit_equipment": "equipment",
    "view_equipment": "equipment", "equipment_detail": "equipment",
    "deactivate_equipment_page": "equipment",
    "view_fault": "fault_reports", "prediction": "maintenance_prediction",
}


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            flash("Please log in to continue.", "warning")
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapped


def roles_required(*roles):
    def decorator(view):
        @wraps(view)
        @login_required
        def wrapped(*args, **kwargs):
            if session.get("role") not in roles:
                flash("Access denied: your role cannot open that page.", "danger")
                return redirect(url_for("dashboard"))
            return view(*args, **kwargs)
        return wrapped
    return decorator


def can(action):
    """Permission check used by both routes and templates."""
    role = session.get("role")
    rules = {
        "manage_equipment": (ADMIN,),
        "inspect": (ADMIN, INSPECTOR),
        "maintain": (ADMIN, ENGINEER),
        "reports": (ADMIN, MANAGER),
    }
    return role in rules.get(action, ())


@app.context_processor
def inject_layout():
    if "user_id" not in session:
        return {"can": can}
    role = session.get("role")
    nav = [item for item in NAV_ITEMS if role in item[3]]
    open_faults = pending_users = 0
    try:
        open_faults = query_one("SELECT COUNT(*) AS n FROM fault_reports WHERE status <> 'Closed'")["n"]
        if role == ADMIN:
            pending_users = query_one("SELECT COUNT(*) AS n FROM users WHERE status='Inactive'")["n"]
    except Exception:
        pass
    active = NAV_GROUPS.get(request.endpoint, request.endpoint)
    return {
        "nav_items": nav,
        "active_nav": active,
        "name": session.get("name"),
        "role": role,
        "open_fault_count": open_faults,
        "pending_user_count": pending_users,
        "can": can,
        "today": date.today(),
    }


@app.template_filter("dt")
def format_datetime(value, fmt="%d %b %Y"):
    if not value:
        return "-"
    if isinstance(value, str):
        return value
    return value.strftime(fmt)


# ==========================================================
# Database helpers
# ==========================================================

def query_all(sql, args=()):
    cur = mysql.connection.cursor(MySQLdb.cursors.DictCursor)
    cur.execute(sql, args)
    rows = cur.fetchall()
    cur.close()
    return list(rows)


def query_one(sql, args=()):
    cur = mysql.connection.cursor(MySQLdb.cursors.DictCursor)
    cur.execute(sql, args)
    row = cur.fetchone()
    cur.close()
    return row


def execute(sql, args=(), commit=True):
    cur = mysql.connection.cursor()
    cur.execute(sql, args)
    last_id = cur.lastrowid
    cur.close()
    if commit:
        mysql.connection.commit()
    return last_id


# ==========================================================
# Equipment parameter limits
# ==========================================================

PARAMETERS = ["Temperature", "Pressure", "Vibration", "Current", "Voltage"]
PARAM_UNITS = {"Temperature": "°C", "Pressure": "bar", "Vibration": "mm/s",
               "Current": "A", "Voltage": "V"}
# Used when an equipment has no limits configured yet
DEFAULT_LIMITS = {
    "Temperature": (20, 80), "Pressure": (5, 10), "Vibration": (0, 3),
    "Current": (10, 40), "Voltage": (400, 440),
}


def get_limits(equip_id):
    rows = query_all(
        "SELECT parameter_name, min_value, max_value, unit "
        "FROM equipments_parameter WHERE equip_id=%s", (equip_id,))
    limits = {}
    for p in PARAMETERS:
        lo, hi = DEFAULT_LIMITS[p]
        limits[p] = {"min": float(lo), "max": float(hi),
                     "unit": PARAM_UNITS[p], "configured": False}
    for r in rows:
        name = r["parameter_name"].strip().title()
        if name in limits:
            limits[name] = {"min": float(r["min_value"]), "max": float(r["max_value"]),
                            "unit": PARAM_UNITS[name], "configured": True}
    return limits


def save_default_limits(equip_id):
    for p in PARAMETERS:
        lo, hi = DEFAULT_LIMITS[p]
        execute("""INSERT IGNORE INTO equipments_parameter
                   (equip_id, parameter_name, min_value, max_value, unit)
                   VALUES (%s,%s,%s,%s,%s)""",
                (equip_id, p, lo, hi, PARAM_UNITS[p]), commit=False)
    mysql.connection.commit()


# ==========================================================
# AI model (Random Forest)
# ==========================================================

model = load(os.path.join(BASE_DIR, "maintenance_model.pkl"))
label_encoders = load(os.path.join(BASE_DIR, "label_encoders.pkl"))
feature_columns = load(os.path.join(BASE_DIR, "feature_columns.pkl"))

NUMERIC_FEATURES = ["temperature", "pressure", "vibration", "current", "voltage", "oil_level"]
FLAG_FEATURES = ["oil_leakage", "water_leakage", "rust", "abnormal_noise",
                 "smoke", "loose_bolts", "physical_damage"]
MODEL_FAULT_TYPES = [c for c in label_encoders["fault_type"].classes_ if isinstance(c, str)]
MODEL_SEVERITIES = list(label_encoders["severity"].classes_)

ACTION_INFO = {
    "Replace Bearing": ("High", ["Perform vibration analysis", "Check shaft alignment",
                                 "Test run the equipment after repair"]),
    "Repair Oil Leakage": ("High", ["Replace the oil seal / gasket", "Check the lubrication system",
                                    "Top up and verify oil level"]),
    "Replace Motor": ("Critical", ["Isolate power and inspect electrical connections",
                                   "Test winding insulation, voltage and current",
                                   "Perform a trial run after replacement"]),
    "Routine Inspection": ("Low", ["Continue monitoring the equipment",
                                   "Follow the preventive maintenance schedule"]),
    "Change Lubrication Oil": ("Medium", ["Drain and flush old oil", "Refill with recommended grade",
                                          "Replace the oil filter"]),
    "Clean Cooling System": ("Medium", ["Clean heat exchanger / fins", "Check coolant flow",
                                        "Verify temperature after cleaning"]),
    "Electrical Inspection": ("High", ["Check terminals and cabling for looseness",
                                       "Measure supply voltage and phase balance",
                                       "Inspect protection relays and breakers"]),
    "Perform Shaft Alignment": ("High", ["Laser-align shaft and coupling", "Check foundation bolts",
                                         "Re-measure vibration after alignment"]),
    "Perform Vibration Analysis": ("Medium", ["Run FFT vibration spectrum analysis",
                                              "Check bearings and imbalance",
                                              "Compare against baseline readings"]),
    "Repair Water Leakage": ("High", ["Locate and seal the leak point", "Check pipe joints and gaskets",
                                      "Inspect for corrosion around the leak"]),
    "Replace Seal": ("Medium", ["Replace the damaged seal", "Inspect shaft sleeve for wear",
                                "Check for leakage after replacement"]),
    "Tighten Loose Bolts": ("Low", ["Torque bolts to specification", "Check for missing washers",
                                    "Re-check after 24 hours of operation"]),
}


def normalize_fault_type(fault_type):
    """Map portal fault names onto the classes the model was trained with."""
    ft = (fault_type or "").lower()
    keywords = [
        ("bearing", "Bearing Failure"), ("oil leak", "Oil Leakage"),
        ("water leak", "Water Leakage"), ("motor", "Motor Failure"),
        ("electrical", "Electrical Fault"), ("loose", "Loose Bolts"),
        ("shaft", "Shaft Misalignment"), ("vibration", "High Vibration"),
        ("temperature", "Overheating"), ("overheat", "Overheating"),
        ("lubric", "Lubrication Failure"), ("seal", "Seal Damage"),
    ]
    for key, value in keywords:
        if key in ft:
            return value
    return None  # "None", Corrosion, Physical Damage -> model's "no fault" class


def _encode(column, value):
    classes = list(label_encoders[column].classes_)
    if value in classes:
        return classes.index(value)
    for i, c in enumerate(classes):  # missing / unknown -> NaN class if present
        if isinstance(c, float) and math.isnan(c):
            return i
    return 0


def ai_predict(readings, fault_type=None, severity="Medium"):
    """Run the Random Forest model. `readings` is any dict with the inspection fields."""
    row = {k: float(readings.get(k) or 0) for k in NUMERIC_FEATURES}
    for k in FLAG_FEATURES:
        row[k] = _encode(k, readings.get(k) or "No")
    row["fault_type"] = _encode("fault_type", normalize_fault_type(fault_type))
    row["severity"] = _encode("severity", severity if severity in MODEL_SEVERITIES else "Medium")

    df = pd.DataFrame([row])[feature_columns]
    proba = model.predict_proba(df)[0]
    action_classes = label_encoders["action_taken"].classes_
    ranked = sorted(zip(model.classes_, proba), key=lambda x: x[1], reverse=True)
    top = [(action_classes[int(cls)], round(p * 100, 1)) for cls, p in ranked[:3]]

    action, confidence = top[0]
    priority, checks = ACTION_INFO.get(action, ("Medium", ["Inspect equipment thoroughly",
                                                           "Test equipment before returning to service"]))
    if severity == "High" and priority in ("Low", "Medium"):
        priority = "High"
    return {"action": action, "confidence": confidence, "priority": priority,
            "checks": checks, "top": top,
            "model_fault_type": normalize_fault_type(fault_type) or "None"}


def ai_summary_text(pred):
    return (f"AI recommends: {pred['action']} (confidence {pred['confidence']}%). "
            f"Checks: " + "; ".join(pred["checks"]) + ".")


# ==========================================================
# Inspection rules
# ==========================================================

def determine_fault_type(st, flags):
    if flags["smoke"] == "Yes":
        return "Motor Failure"
    if flags["oil_leakage"] == "Yes":
        return "Oil Leakage"
    if flags["water_leakage"] == "Yes":
        return "Water Leakage"
    if flags["abnormal_noise"] == "Yes" and st["Vibration"] == "Abnormal":
        return "Bearing Failure"
    if st["Vibration"] == "Abnormal":
        return "High Vibration"
    if st["Temperature"] == "Abnormal":
        return "Overheating"
    if st["Current"] == "Abnormal" or st["Voltage"] == "Abnormal":
        return "Electrical Fault"
    if flags["loose_bolts"] == "Yes":
        return "Loose Bolts"
    if st["Pressure"] == "Abnormal":
        return "Seal Damage"
    if flags["rust"] == "Yes":
        return "Corrosion"
    if flags["physical_damage"] == "Yes":
        return "Physical Damage"
    if st["Oil Level"] == "Abnormal":
        return "Lubrication Failure"
    return "None"


FLAG_PENALTY = {"oil_leakage": 10, "water_leakage": 10, "rust": 5, "abnormal_noise": 10,
                "smoke": 15, "loose_bolts": 5, "physical_damage": 15}


# ==========================================================
# Auth
# ==========================================================

@app.route("/")
def home():
    if "user_id" in session:
        return redirect(url_for("dashboard"))
    return redirect(url_for("login"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if "user_id" in session:
        return redirect(url_for("dashboard"))
    if request.method == "POST":
        email = request.form.get("email", "").strip()
        password = request.form.get("password", "")
        user = query_one("SELECT * FROM users WHERE email=%s AND password=%s",
                         (email, password))
        if user and user.get("status") == "Inactive":
            flash("Your account is awaiting Admin approval (or has been deactivated).", "warning")
            return render_template("login.html")
        if user:
            session.clear()
            session["user_id"] = user["user_id"]
            session["name"] = user["name"]
            session["email"] = user["email"]
            session["role"] = user["role"]
            flash(f"Welcome back, {user['name']}!", "success")
            return redirect(url_for("dashboard"))
        flash("Invalid email or password.", "danger")
    return render_template("login.html")


SELF_SIGNUP_ROLES = (INSPECTOR, ENGINEER, MANAGER)  # Admin accounts can't be self-created


@app.route("/register", methods=["GET", "POST"])
def register():
    if "user_id" in session:
        return redirect(url_for("dashboard"))
    departments = query_all("SELECT dept_id, dept_name FROM departments "
                            "WHERE status='Active' ORDER BY dept_name")
    form = request.form.to_dict() if request.method == "POST" else {}
    if request.method == "POST":
        name = form.get("name", "").strip()
        email = form.get("email", "").strip().lower()
        password = form.get("password", "")
        role = form.get("role", "")
        error = None
        if not name or not email or not form.get("dept_id"):
            error = "Please fill in all required fields."
        elif role not in SELF_SIGNUP_ROLES:
            error = "Please choose a valid role."
        elif len(password) < 6:
            error = "Password must be at least 6 characters."
        elif password != form.get("confirm_password"):
            error = "Passwords do not match."
        if error:
            flash(error, "danger")
            return render_template("register.html", departments=departments,
                                   roles=SELF_SIGNUP_ROLES, form=form)
        try:
            execute("""INSERT INTO users (name, email, password, role, dept_id, designation, status)
                       VALUES (%s,%s,%s,%s,%s,%s,'Inactive')""",
                    (name, email, password, role, form["dept_id"],
                     form.get("designation", "").strip() or None))
        except MySQLdb.IntegrityError:
            flash("An account with this email already exists.", "danger")
            return render_template("register.html", departments=departments,
                                   roles=SELF_SIGNUP_ROLES, form=form)
        flash("Account created! An Admin must approve it before you can log in.", "success")
        return redirect(url_for("login"))
    return render_template("register.html", departments=departments,
                           roles=SELF_SIGNUP_ROLES, form=form)


@app.route("/users")
@roles_required(ADMIN)
def users():
    rows = query_all("""SELECT u.user_id, u.name, u.email, u.role, u.designation, u.status,
                               u.created_at, d.dept_name
                        FROM users u LEFT JOIN departments d ON u.dept_id=d.dept_id
                        ORDER BY (u.status='Inactive') DESC, u.created_at DESC""")
    return render_template("users.html", users=rows, roles=ALL_ROLES)


@app.route("/users/<int:uid>/update", methods=["POST"])
@roles_required(ADMIN)
def update_user(uid):
    status = request.form.get("status")
    role = request.form.get("role")
    if uid == session["user_id"] and (status == "Inactive" or (role and role != ADMIN)):
        flash("You can't deactivate or demote your own Admin account.", "warning")
        return redirect(url_for("users"))
    if status in ("Active", "Inactive"):
        execute("UPDATE users SET status=%s WHERE user_id=%s", (status, uid))
        flash("Account " + ("approved / activated." if status == "Active" else "deactivated."), "success")
    if role in ALL_ROLES:
        execute("UPDATE users SET role=%s WHERE user_id=%s", (role, uid))
        flash(f"Role changed to {role}.", "success")
    return redirect(url_for("users"))


@app.route("/logout")
def logout():
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for("login"))


@app.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    uid = session["user_id"]
    if request.method == "POST":
        current = request.form.get("current_password", "")
        new = request.form.get("new_password", "")
        confirm = request.form.get("confirm_password", "")
        user = query_one("SELECT password FROM users WHERE user_id=%s", (uid,))
        if not user or user["password"] != current:
            flash("Current password is incorrect.", "danger")
        elif len(new) < 6:
            flash("New password must be at least 6 characters.", "warning")
        elif new != confirm:
            flash("New passwords do not match.", "warning")
        else:
            execute("UPDATE users SET password=%s WHERE user_id=%s", (new, uid))
            flash("Password updated successfully.", "success")
        return redirect(url_for("profile"))

    user = query_one("""SELECT u.*, d.dept_name FROM users u
                        LEFT JOIN departments d ON u.dept_id=d.dept_id
                        WHERE u.user_id=%s""", (uid,))
    stats = {
        "inspections": query_one("SELECT COUNT(*) n FROM inspection WHERE user_id=%s", (uid,))["n"],
        "faults": query_one("SELECT COUNT(*) n FROM fault_reports WHERE user_id=%s", (uid,))["n"],
        "maintenance": query_one("SELECT COUNT(*) n FROM maintenance_records WHERE user_id=%s", (uid,))["n"],
    }
    return render_template("profile.html", user=user, stats=stats)


# ==========================================================
# Dashboard
# ==========================================================

@app.route("/dashboard")
@login_required
def dashboard():
    count = lambda sql: query_one(sql)["n"]
    cards = {
        "total_equipment": count("SELECT COUNT(*) n FROM equipments"),
        "healthy": count("SELECT COUNT(*) n FROM equipments WHERE status='Active'"),
        "open_faults": count("SELECT COUNT(*) n FROM fault_reports WHERE status<>'Closed'"),
        "under_maintenance": count("SELECT COUNT(*) n FROM equipments WHERE status='Under Maintenance'"),
        "inspections": count("SELECT COUNT(*) n FROM inspection"),
        "avg_health": query_one("SELECT ROUND(AVG(health_score),1) n FROM inspection")["n"] or 0,
    }
    status_chart = query_all("SELECT status, COUNT(*) n FROM equipments GROUP BY status")
    severity_chart = query_all("""SELECT severity, COUNT(*) n FROM fault_reports
                                  WHERE status<>'Closed' GROUP BY severity""")
    recent_faults = query_all("""
        SELECT f.fault_id, f.fault_type, f.severity, f.status, f.reported_at, e.equip_name
        FROM fault_reports f JOIN equipments e ON f.equip_id=e.equip_id
        ORDER BY f.reported_at DESC LIMIT 5""")
    recent_inspections = query_all("""
        SELECT i.inspection_id, i.inspection_date, i.health_score, i.overall_status,
               e.equip_name, u.name AS inspector
        FROM inspection i
        JOIN equipments e ON i.equip_id=e.equip_id
        JOIN users u ON i.user_id=u.user_id
        ORDER BY i.inspection_date DESC, i.inspection_time DESC LIMIT 5""")
    upcoming = query_all("""
        SELECT m.next_maintenance_date, m.repair_action, e.equip_name, e.equip_id
        FROM maintenance_records m JOIN equipments e ON m.equip_id=e.equip_id
        WHERE m.next_maintenance_date >= CURDATE()
        ORDER BY m.next_maintenance_date LIMIT 5""")
    return render_template("dashboard.html", cards=cards, status_chart=status_chart,
                           severity_chart=severity_chart, recent_faults=recent_faults,
                           recent_inspections=recent_inspections, upcoming=upcoming)


# ==========================================================
# Equipment
# ==========================================================

EQUIPMENT_LIST_SQL = """
    SELECT e.*, d.dept_name,
      (SELECT COUNT(*) FROM fault_reports f
        WHERE f.equip_id=e.equip_id AND f.status<>'Closed') AS open_faults,
      (SELECT i.health_score FROM inspection i WHERE i.equip_id=e.equip_id
        ORDER BY i.inspection_date DESC, i.inspection_time DESC LIMIT 1) AS last_health
    FROM equipments e JOIN departments d ON e.dept_id=d.dept_id
"""


@app.route("/equipment")
@login_required
def equipment():
    q = request.args.get("q", "").strip()
    status = request.args.get("status", "")
    sql, args, where = EQUIPMENT_LIST_SQL, [], []
    if q:
        where.append("(e.equip_name LIKE %s OR e.equip_code LIKE %s OR e.location LIKE %s)")
        args += [f"%{q}%"] * 3
    if status:
        where.append("e.status=%s")
        args.append(status)
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY e.equip_name"
    equipments = query_all(sql, args)
    summary = {r["status"]: r["n"] for r in
               query_all("SELECT status, COUNT(*) n FROM equipments GROUP BY status")}
    return render_template("equipment.html", equipments=equipments, q=q,
                           status=status, summary=summary)


@app.route("/view_equipment")
@login_required
def view_equipment():
    return redirect(url_for("equipment"))


@app.route("/equipment/<int:id>")
@login_required
def equipment_detail(id):
    eq = query_one("""SELECT e.*, d.dept_name FROM equipments e
                      JOIN departments d ON e.dept_id=d.dept_id WHERE e.equip_id=%s""", (id,))
    if not eq:
        abort(404)
    limits = get_limits(id)
    inspections = query_all("""
        SELECT i.*, u.name AS inspector FROM inspection i
        JOIN users u ON i.user_id=u.user_id
        WHERE i.equip_id=%s ORDER BY i.inspection_date DESC, i.inspection_time DESC""", (id,))
    faults = query_all("""SELECT * FROM fault_reports WHERE equip_id=%s
                          ORDER BY reported_at DESC""", (id,))
    records = query_all("""
        SELECT m.*, u.name AS engineer FROM maintenance_records m
        JOIN users u ON m.user_id=u.user_id
        WHERE m.equip_id=%s ORDER BY m.maintenance_date DESC""", (id,))
    trend = list(reversed([{"date": format_datetime(i["inspection_date"]),
                            "score": float(i["health_score"] or 0)} for i in inspections[:12]]))
    return render_template("equipment_detail.html", eq=eq, limits=limits,
                           inspections=inspections, faults=faults, records=records,
                           trend=trend, parameters=PARAMETERS)


@app.route("/equipment/<int:id>/parameters", methods=["POST"])
@roles_required(ADMIN)
def update_parameters(id):
    for p in PARAMETERS:
        lo = request.form.get(f"{p}_min")
        hi = request.form.get(f"{p}_max")
        if lo in (None, "") or hi in (None, ""):
            continue
        if float(lo) > float(hi):
            flash(f"{p}: minimum cannot be greater than maximum.", "warning")
            return redirect(url_for("equipment_detail", id=id))
        execute("""INSERT INTO equipments_parameter
                   (equip_id, parameter_name, min_value, max_value, unit)
                   VALUES (%s,%s,%s,%s,%s)
                   ON DUPLICATE KEY UPDATE min_value=VALUES(min_value),
                     max_value=VALUES(max_value), unit=VALUES(unit)""",
                (id, p, lo, hi, PARAM_UNITS[p]), commit=False)
    mysql.connection.commit()
    flash("Operating limits saved.", "success")
    return redirect(url_for("equipment_detail", id=id))


def _equipment_form_values():
    f = request.form
    return (f["equip_code"].strip(), f["equip_name"].strip(), f["equip_type"].strip(),
            f["dept_id"], f.get("manufacturer") or None, f.get("installation_date") or None,
            f.get("last_inspection_date") or None, f.get("location") or None,
            f.get("status", "Active"), f.get("qr_code_path") or None)


@app.route("/add_equipment", methods=["GET", "POST"])
@roles_required(ADMIN)
def add_equipment():
    if request.method == "POST":
        try:
            new_id = execute("""
                INSERT INTO equipments (equip_code, equip_name, equip_type, dept_id,
                  manufacturer, installation_date, last_inspection_date, location,
                  status, qr_code_path)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""", _equipment_form_values())
        except MySQLdb.IntegrityError:
            flash("Equipment code already exists. Use a unique code.", "danger")
            return redirect(url_for("add_equipment"))
        save_default_limits(new_id)
        flash("Equipment added. Default operating limits were created — review them below.", "success")
        return redirect(url_for("equipment_detail", id=new_id))
    departments = query_all("SELECT dept_id, dept_name FROM departments ORDER BY dept_name")
    return render_template("equipment_form.html", eq=None, departments=departments)


@app.route("/edit_equipment/<int:id>", methods=["GET", "POST"])
@roles_required(ADMIN)
def edit_equipment(id):
    eq = query_one("SELECT * FROM equipments WHERE equip_id=%s", (id,))
    if not eq:
        abort(404)
    if request.method == "POST":
        try:
            execute("""
                UPDATE equipments SET equip_code=%s, equip_name=%s, equip_type=%s,
                  dept_id=%s, manufacturer=%s, installation_date=%s,
                  last_inspection_date=%s, location=%s, status=%s, qr_code_path=%s
                WHERE equip_id=%s""", _equipment_form_values() + (id,))
        except MySQLdb.IntegrityError:
            flash("Equipment code already exists. Use a unique code.", "danger")
            return redirect(url_for("edit_equipment", id=id))
        flash("Equipment updated successfully.", "success")
        return redirect(url_for("equipment_detail", id=id))
    departments = query_all("SELECT dept_id, dept_name FROM departments ORDER BY dept_name")
    return render_template("equipment_form.html", eq=eq, departments=departments)


@app.route("/deactivate_equipment")
@roles_required(ADMIN)
def deactivate_equipment_page():
    equipments = query_all(EQUIPMENT_LIST_SQL + " ORDER BY e.status, e.equip_name")
    return render_template("deactivate_equipment.html", equipments=equipments)


@app.route("/deactivate_equipment/<int:id>", methods=["POST"])
@roles_required(ADMIN)
def deactivate_equipment(id):
    execute("UPDATE equipments SET status='Inactive' WHERE equip_id=%s", (id,))
    flash("Equipment has been deactivated.", "success")
    return redirect(request.referrer or url_for("deactivate_equipment_page"))


@app.route("/activate_equipment/<int:id>", methods=["POST"])
@roles_required(ADMIN)
def activate_equipment(id):
    execute("UPDATE equipments SET status='Active' WHERE equip_id=%s", (id,))
    flash("Equipment re-activated.", "success")
    return redirect(request.referrer or url_for("deactivate_equipment_page"))


@app.route("/api/equipment/<int:id>/limits")
@login_required
def api_limits(id):
    return jsonify(get_limits(id))


# ==========================================================
# Inspections
# ==========================================================

@app.route("/inspection")
@roles_required(ADMIN, INSPECTOR)
def inspection():
    equipments = query_all("""SELECT equip_id, equip_code, equip_name, status FROM equipments
                              WHERE status<>'Inactive' ORDER BY equip_name""")
    selected = request.args.get("equip_id", type=int)
    return render_template("inspection_form.html", equipments=equipments, selected=selected,
                           now=datetime.now())


@app.route("/save_inspection", methods=["POST"])
@roles_required(ADMIN, INSPECTOR)
def save_inspection():
    f = request.form
    equip_id = f["equip_id"]
    user_id = session["user_id"]

    values = {k: float(f.get(k) or 0) for k in NUMERIC_FEATURES}
    flags = {k: ("Yes" if f.get(k) else "No") for k in FLAG_FEATURES}

    limits = get_limits(equip_id)
    st = {}
    for p in PARAMETERS:
        v = values[p.lower()]
        st[p] = "Normal" if limits[p]["min"] <= v <= limits[p]["max"] else "Abnormal"
    st["Oil Level"] = "Normal" if values["oil_level"] >= 70 else "Abnormal"

    health = 100 - 10 * sum(1 for s in st.values() if s == "Abnormal")
    health -= sum(FLAG_PENALTY[k] for k, v in flags.items() if v == "Yes")
    health = max(0, health)

    overall = "Normal" if health >= 90 else "Warning" if health >= 70 else "Critical"
    equip_status = "Under Maintenance" if overall == "Critical" else "Active"

    insp_id = execute("""
        INSERT INTO inspection (equip_id, user_id, inspection_date, inspection_time,
          temperature, temperature_status, pressure, pressure_status,
          vibration, vibration_status, current, current_status,
          voltage, voltage_status, oil_level, oil_level_status,
          oil_leakage, water_leakage, rust, abnormal_noise, smoke, loose_bolts,
          physical_damage, overall_status, health_score, remarks)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,
                %s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
        (equip_id, user_id, f["inspection_date"], f["inspection_time"],
         values["temperature"], st["Temperature"], values["pressure"], st["Pressure"],
         values["vibration"], st["Vibration"], values["current"], st["Current"],
         values["voltage"], st["Voltage"], values["oil_level"], st["Oil Level"],
         flags["oil_leakage"], flags["water_leakage"], flags["rust"],
         flags["abnormal_noise"], flags["smoke"], flags["loose_bolts"],
         flags["physical_damage"], overall, health, f.get("remarks", "")),
        commit=False)

    execute("UPDATE equipments SET status=%s, last_inspection_date=%s WHERE equip_id=%s",
            (equip_status, f["inspection_date"], equip_id), commit=False)

    # Images
    for image in request.files.getlist("inspection_images"):
        if image and image.filename:
            ext = image.filename.rsplit(".", 1)[-1].lower()
            if ext not in ALLOWED_IMAGE_EXT:
                continue
            filename = f"insp{insp_id}_{datetime.now():%Y%m%d%H%M%S%f}_{secure_filename(image.filename)}"
            image.save(os.path.join(UPLOAD_DIR, filename))
            execute("INSERT INTO inspection_images (inspection_id, image_path) VALUES (%s,%s)",
                    (insp_id, "uploads/inspection_images/" + filename), commit=False)

    fault_type = determine_fault_type(st, flags)
    severity = "High" if overall == "Critical" else "Medium" if overall == "Warning" else "Low"
    pred = ai_predict({**values, **flags}, fault_type, severity)

    fault_id = None
    if overall != "Normal":
        fault_id = execute("""INSERT INTO fault_reports
                              (inspection_id, equip_id, user_id, fault_type, severity)
                              VALUES (%s,%s,%s,%s,%s)""",
                           (insp_id, equip_id, user_id,
                            fault_type if fault_type != "None" else "General Degradation",
                            severity), commit=False)

    db_priority = "High" if pred["priority"] in ("High", "Critical") else pred["priority"]
    execute("""INSERT INTO maintenance_recommendation
               (inspection_id, equip_id, recommendation_text, priority)
               VALUES (%s,%s,%s,%s)""",
            (insp_id, equip_id, ai_summary_text(pred), db_priority), commit=False)
    mysql.connection.commit()

    if fault_id:
        flash(f"Health score {health}% ({overall}). Fault report #{fault_id} was generated "
              f"and the AI recommends: {pred['action']}.", "warning")
        return redirect(url_for("view_fault", fault_id=fault_id))
    flash(f"Inspection saved. Health score {health}% — equipment is in normal condition.", "success")
    return redirect(url_for("prediction", inspection_id=insp_id))


@app.route("/inspections")
@login_required
def inspections():
    status = request.args.get("status", "")
    sql = """SELECT i.inspection_id, i.inspection_date, i.inspection_time, i.health_score,
                    i.overall_status, e.equip_name, e.equip_code, u.name AS inspector,
                    f.fault_id
             FROM inspection i
             JOIN equipments e ON i.equip_id=e.equip_id
             JOIN users u ON i.user_id=u.user_id
             LEFT JOIN fault_reports f ON f.inspection_id=i.inspection_id"""
    args = []
    if status:
        sql += " WHERE i.overall_status=%s"
        args.append(status)
    sql += " ORDER BY i.inspection_date DESC, i.inspection_time DESC"
    return render_template("inspections.html", inspections=query_all(sql, args), status=status)


# ==========================================================
# Fault reports
# ==========================================================

@app.route("/fault_reports")
@login_required
def fault_reports():
    status = request.args.get("status", "")
    severity = request.args.get("severity", "")
    count = lambda where: query_one(f"SELECT COUNT(*) n FROM fault_reports {where}")["n"]
    cards = {
        "total": count(""), "open": count("WHERE status='Open'"),
        "in_progress": count("WHERE status='In Progress'"),
        "closed": count("WHERE status='Closed'"),
    }
    sql = """SELECT f.*, e.equip_name, e.equip_code, u.name AS reporter
             FROM fault_reports f
             JOIN equipments e ON f.equip_id=e.equip_id
             JOIN users u ON f.user_id=u.user_id"""
    where, args = [], []
    if status:
        where.append("f.status=%s")
        args.append(status)
    if severity:
        where.append("f.severity=%s")
        args.append(severity)
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY FIELD(f.status,'Open','In Progress','Closed'), f.reported_at DESC"
    return render_template("fault_reports.html", reports=query_all(sql, args), cards=cards,
                           status=status, severity=severity)


def load_inspection(inspection_id):
    insp = query_one("""SELECT i.*, u.name AS inspector FROM inspection i
                        JOIN users u ON i.user_id=u.user_id
                        WHERE i.inspection_id=%s""", (inspection_id,))
    images = query_all("SELECT * FROM inspection_images WHERE inspection_id=%s", (inspection_id,))
    return insp, images


@app.route("/view_fault/<int:fault_id>")
@login_required
def view_fault(fault_id):
    fault = query_one("""
        SELECT f.*, e.equip_name, e.equip_code, e.location, e.status AS equip_status,
               u.name AS reporter
        FROM fault_reports f
        JOIN equipments e ON f.equip_id=e.equip_id
        JOIN users u ON f.user_id=u.user_id
        WHERE f.fault_id=%s""", (fault_id,))
    if not fault:
        abort(404)
    insp, images = load_inspection(fault["inspection_id"])
    limits = get_limits(fault["equip_id"])
    ai = ai_predict(insp, fault["fault_type"], fault["severity"]) if insp else None
    records = query_all("""SELECT m.*, u.name AS engineer FROM maintenance_records m
                           JOIN users u ON m.user_id=u.user_id
                           WHERE m.fault_id=%s ORDER BY m.maintenance_id DESC""", (fault_id,))
    return render_template("fault_detail.html", fault=fault, insp=insp, images=images,
                           limits=limits, ai=ai, records=records, parameters=PARAMETERS)


@app.route("/update_fault/<int:fault_id>", methods=["POST"])
@roles_required(ADMIN, ENGINEER)
def update_fault(fault_id):
    status = request.form["status"]
    if status not in ("Open", "In Progress", "Closed"):
        abort(400)
    fault = query_one("SELECT equip_id FROM fault_reports WHERE fault_id=%s", (fault_id,))
    execute("UPDATE fault_reports SET status=%s WHERE fault_id=%s", (status, fault_id), commit=False)
    if status == "In Progress":
        execute("UPDATE equipments SET status='Under Maintenance' WHERE equip_id=%s",
                (fault["equip_id"],), commit=False)
    mysql.connection.commit()
    flash(f"Fault #{fault_id} marked as {status}.", "success")
    return redirect(url_for("view_fault", fault_id=fault_id))


@app.route("/update_maintenance/<int:fault_id>", methods=["GET", "POST"])
@login_required
def update_maintenance(fault_id):
    if request.method == "GET":
        return redirect(url_for("view_fault", fault_id=fault_id) + "#maintenance")
    if not can("maintain"):
        flash("Only Maintenance Engineers or Admins can log maintenance.", "danger")
        return redirect(url_for("view_fault", fault_id=fault_id))

    f = request.form
    status = f.get("status", "In Progress")
    fault = query_one("SELECT equip_id FROM fault_reports WHERE fault_id=%s", (fault_id,))
    if not fault:
        abort(404)
    equip_id = fault["equip_id"]

    execute("""INSERT INTO maintenance_records
               (user_id, fault_id, equip_id, maintenance_date, repair_action, status,
                next_maintenance_date, remarks)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
            (session["user_id"], fault_id, equip_id, f["maintenance_date"], f["repair_action"],
             status, f.get("next_maintenance_date") or None, f.get("remarks", "")),
            commit=False)

    if status == "Completed":
        execute("UPDATE fault_reports SET status='Closed', action_taken=%s WHERE fault_id=%s",
                (f["repair_action"], fault_id), commit=False)
        # Equipment goes back to Active only if no other open faults remain
        others = query_one("""SELECT COUNT(*) n FROM fault_reports
                              WHERE equip_id=%s AND status<>'Closed' AND fault_id<>%s""",
                           (equip_id, fault_id))["n"]
        if not others:
            execute("UPDATE equipments SET status='Active' WHERE equip_id=%s", (equip_id,), commit=False)
        execute("""UPDATE maintenance_recommendation r JOIN fault_reports fr
                   ON r.inspection_id=fr.inspection_id SET r.status='Completed'
                   WHERE fr.fault_id=%s""", (fault_id,), commit=False)
    elif status == "In Progress":
        execute("UPDATE fault_reports SET status='In Progress' WHERE fault_id=%s", (fault_id,), commit=False)
        execute("UPDATE equipments SET status='Under Maintenance' WHERE equip_id=%s", (equip_id,), commit=False)
        execute("""UPDATE maintenance_recommendation r JOIN fault_reports fr
                   ON r.inspection_id=fr.inspection_id SET r.status='Accepted'
                   WHERE fr.fault_id=%s""", (fault_id,), commit=False)
    mysql.connection.commit()

    flash("Maintenance record saved." + (" Fault closed and equipment returned to service."
                                         if status == "Completed" else ""), "success")
    return redirect(url_for("view_fault", fault_id=fault_id))


# ==========================================================
# Maintenance history
# ==========================================================

@app.route("/maintenance")
@login_required
def maintenance():
    status = request.args.get("status", "")
    count = lambda where: query_one(f"SELECT COUNT(*) n FROM maintenance_records {where}")["n"]
    cards = {"total": count(""), "pending": count("WHERE status='Pending'"),
             "in_progress": count("WHERE status='In Progress'"),
             "completed": count("WHERE status='Completed'")}
    sql = """SELECT m.*, e.equip_name, e.equip_code, u.name AS engineer, f.fault_type
             FROM maintenance_records m
             JOIN equipments e ON m.equip_id=e.equip_id
             JOIN users u ON m.user_id=u.user_id
             JOIN fault_reports f ON m.fault_id=f.fault_id"""
    args = []
    if status:
        sql += " WHERE m.status=%s"
        args.append(status)
    sql += " ORDER BY m.maintenance_date DESC, m.maintenance_id DESC"
    return render_template("maintenance.html", records=query_all(sql, args),
                           cards=cards, status=status)


@app.route("/history")
@login_required
def history():  # old sidebar link
    return redirect(url_for("maintenance"))


# ==========================================================
# AI prediction
# ==========================================================

@app.route("/maintenance_prediction", methods=["GET", "POST"])
@login_required
def maintenance_prediction():
    rows = query_all("""
        SELECT i.*, e.equip_name, e.equip_code, f.fault_id, f.fault_type, f.severity,
               f.status AS fault_status
        FROM inspection i
        JOIN equipments e ON i.equip_id=e.equip_id
        LEFT JOIN fault_reports f ON i.inspection_id=f.inspection_id
        ORDER BY i.inspection_date DESC, i.inspection_time DESC LIMIT 50""")
    for r in rows:
        sev = r["severity"] or ("High" if r["overall_status"] == "Critical" else "Low")
        r["ai"] = ai_predict(r, r["fault_type"], sev)

    whatif, form = None, {}
    if request.method == "POST":
        form = request.form.to_dict()
        readings = {k: form.get(k) or 0 for k in NUMERIC_FEATURES}
        readings.update({k: ("Yes" if form.get(k) else "No") for k in FLAG_FEATURES})
        whatif = ai_predict(readings, form.get("fault_type") or None, form.get("severity", "Medium"))

    return render_template("maintenance_prediction.html", rows=rows, whatif=whatif, form=form,
                           fault_types=MODEL_FAULT_TYPES, severities=["Low", "Medium", "High", "Critical"],
                           flags=FLAG_FEATURES)


@app.route("/prediction/<int:inspection_id>")
@login_required
def prediction(inspection_id):
    insp, images = load_inspection(inspection_id)
    if not insp:
        abort(404)
    eq = query_one("""SELECT e.*, d.dept_name FROM equipments e
                      JOIN departments d ON e.dept_id=d.dept_id WHERE e.equip_id=%s""",
                   (insp["equip_id"],))
    fault = query_one("SELECT * FROM fault_reports WHERE inspection_id=%s", (inspection_id,))
    sev = fault["severity"] if fault else ("High" if insp["overall_status"] == "Critical" else "Low")
    ai = ai_predict(insp, fault["fault_type"] if fault else None, sev)
    saved = query_one("""SELECT * FROM maintenance_recommendation WHERE inspection_id=%s
                         ORDER BY recommendation_id DESC LIMIT 1""", (inspection_id,))
    return render_template("prediction_ai.html", insp=insp, eq=eq, fault=fault, ai=ai,
                           saved=saved, images=images, limits=get_limits(insp["equip_id"]),
                           parameters=PARAMETERS)


# ==========================================================
# Reports
# ==========================================================

@app.route("/reports")
@roles_required(ADMIN, MANAGER)
def reports():
    data = {
        "fault_types": query_all("SELECT fault_type label, COUNT(*) n FROM fault_reports GROUP BY fault_type ORDER BY n DESC"),
        "severity": query_all("SELECT severity label, COUNT(*) n FROM fault_reports GROUP BY severity"),
        "equip_status": query_all("SELECT status label, COUNT(*) n FROM equipments GROUP BY status"),
        "dept": query_all("""SELECT d.dept_name label, COUNT(e.equip_id) n FROM departments d
                             LEFT JOIN equipments e ON e.dept_id=d.dept_id
                             GROUP BY d.dept_id HAVING n>0 ORDER BY n DESC"""),
        "monthly": query_all("""SELECT DATE_FORMAT(inspection_date,'%%b %%Y') label,
                                  COUNT(*) n, ROUND(AVG(health_score),1) avg_health
                                FROM inspection
                                GROUP BY DATE_FORMAT(inspection_date,'%%Y-%%m'), label
                                ORDER BY MIN(inspection_date)"""),
        "maint_status": query_all("SELECT status label, COUNT(*) n FROM maintenance_records GROUP BY status"),
    }
    for rows in data.values():
        for r in rows:
            r["n"] = int(r["n"])
            if r.get("avg_health") is not None:
                r["avg_health"] = float(r["avg_health"])
    worst = query_all(EQUIPMENT_LIST_SQL + " ORDER BY open_faults DESC, last_health ASC LIMIT 5")
    return render_template("reports.html", data=data, worst=worst)


# ==========================================================
# Errors
# ==========================================================

@app.errorhandler(404)
def not_found(e):
    return render_template("error.html", code=404, message="The page you requested was not found."), 404


@app.errorhandler(413)
def too_large(e):
    flash("Uploaded file is too large (max 10 MB).", "danger")
    return redirect(request.referrer or url_for("dashboard"))


if __name__ == "__main__":
    app.run(debug=True)
