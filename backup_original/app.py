import os
from werkzeug.utils import secure_filename
from datetime import datetime

import MySQLdb
from flask import Flask, flash , redirect, render_template, request,session, request,url_for
from flask_mysqldb import MySQL
import config
from joblib import load
import pandas as pd
app = Flask(__name__)
# ==========================
# Load AI Model
# ==========================

model = load("maintenance_model.pkl")
label_encoders = load("label_encoders.pkl")
feature_columns = load("feature_columns.pkl")

app.secret_key = config.SECRET_KEY

app.config['MYSQL_HOST'] = config.MYSQL_HOST
app.config['MYSQL_USER'] = config.MYSQL_USER
app.config['MYSQL_PASSWORD'] = config.MYSQL_PASSWORD
app.config['MYSQL_DB'] = config.MYSQL_DB

mysql = MySQL(app)   

# ==========================================
# AI Maintenance Recommendation
# ==========================================

def generate_ai_recommendation(inspection, fault):

    fault_type = fault["fault_type"]

    if "Bearing" in fault_type:
        fault_type = "Bearing Failure"

    elif "Oil Leakage" in fault_type:
        fault_type = "Oil Leakage"

    elif "Water Leakage" in fault_type:
        fault_type = "Water Leakage"

    elif "Motor" in fault_type:
        fault_type = "Motor Failure"

    elif "Electrical" in fault_type:
        fault_type = "Electrical Fault"

    elif "Loose Bolts" in fault_type:
        fault_type = "Loose Bolts"

    elif "Shaft" in fault_type:
        fault_type = "Shaft Misalignment"

    elif "Vibration" in fault_type:
        fault_type = "High Vibration"

    elif "Temperature" in fault_type:
        fault_type = "Overheating"

    else:
        fault_type = "None"
        
    ai_data = {

        "temperature": float(inspection["temperature"]),
        "pressure": float(inspection["pressure"]),
        "vibration": float(inspection["vibration"]),
        "current": float(inspection["current"]),
        "voltage": float(inspection["voltage"]),
        "oil_level": float(inspection["oil_level"]),

        "oil_leakage": inspection["oil_leakage"],
        "water_leakage": inspection["water_leakage"],
        "rust": inspection["rust"],
        "abnormal_noise": inspection["abnormal_noise"],
        "smoke": inspection["smoke"],
        "loose_bolts": inspection["loose_bolts"],
        "physical_damage": inspection["physical_damage"],

        "fault_type": fault_type,
        "severity": fault["severity"]
    }

    print("AI Data:", ai_data)

    # Encode categorical columns
    for column in label_encoders:

        if column in ai_data:

            ai_data[column] = label_encoders[column].transform(
                [ai_data[column]]
            )[0]

        print("Encoded AI Data:", ai_data)

    # Create DataFrame
    input_df = pd.DataFrame([ai_data])

    # Arrange columns in training order
    input_df = input_df[feature_columns]

    # Predict action
    prediction = model.predict(input_df)[0]

    predicted_action = label_encoders["action_taken"].inverse_transform(
        [prediction]
    )[0]


    # Confidence
    confidence = model.predict_proba(input_df).max() * 100

    print("Prediction:", prediction)
    print("Predicted Action:", predicted_action)
    print("Confidence:", confidence)

    # Recommendation Templates
    recommendation_map = {

        "Replace Bearing":
f"""
Primary Action:
✔ Replace damaged bearing.

Priority:
High

Confidence:
{confidence:.2f}%

Recommended Checks:
✔ Perform vibration analysis.
✔ Check shaft alignment.
✔ Test equipment after repair.
""",

        "Repair Oil Leakage":
f"""
Primary Action:
✔ Repair oil leakage.

Priority:
High

Confidence:
{confidence:.2f}%

Recommended Checks:
✔ Replace oil seal.
✔ Check lubrication system.
✔ Verify oil level.
""",

        "Replace Motor":
f"""
Primary Action:
✔ Replace motor.

Priority:
Critical

Confidence:
{confidence:.2f}%

Recommended Checks:
✔ Inspect electrical connections.
✔ Test voltage and current.
✔ Perform trial run.
""",

        "Routine Inspection":
f"""
Primary Action:
✔ Continue routine inspection.

Priority:
Low

Confidence:
{confidence:.2f}%

Recommended Checks:
✔ Monitor equipment.
✔ Continue preventive maintenance.
"""
    }

    return recommendation_map.get(
        predicted_action,
f"""
Primary Action:
✔ {predicted_action}

Priority:
Medium

Confidence:
{confidence:.2f}%

Recommended Checks:
✔ Inspect equipment thoroughly.
✔ Test equipment before returning to service.
"""
    )

# ==========================================
# Determine Primary Fault Type
# ==========================================

def determine_fault_type(
    temperature_status,
    pressure_status,
    vibration_status,
    current_status,
    voltage_status,
    oil_leakage,
    water_leakage,
    rust,
    abnormal_noise,
    smoke,
    loose_bolts,
    physical_damage
):

    # Critical faults first
    if smoke == "Yes":
        return "Motor Failure"

    if oil_leakage == "Yes":
        return "Oil Leakage"

    if water_leakage == "Yes":
        return "Water Leakage"

    if abnormal_noise == "Yes" and vibration_status == "Abnormal":
        return "Bearing Failure"

    if vibration_status == "Abnormal":
        return "High Vibration"

    if temperature_status == "Abnormal":
        return "Overheating"

    if current_status == "Abnormal" or voltage_status == "Abnormal":
        return "Electrical Fault"

    if loose_bolts == "Yes":
        return "Loose Bolts"

    if rust == "Yes":
        return "Corrosion"

    if physical_damage == "Yes":
        return "Physical Damage"

    return "None"

@app.route('/')
def home():
    return render_template("login.html")

@app.route('/login',methods=["GET","POST"])
def login():
    if request.method=="POST":

        email =request.form["email"]
        password=request.form["password"]

        cursor=mysql.connection.cursor()
        sql="select * from users where email=%s and password=%s"
        cursor.execute(sql,(email,password))

        user=cursor.fetchone()
        cursor.close()

        if user:
            session["user_id"] = user[0]
            session["name"] = user[1]
            session["email"] = user[2]
            session["role"] = user[4]     # role column

            return redirect(url_for("dashboard"))
        else:
            flash("Invalid Email or password")
            return render_template("login.html")
        
    return render_template("login.html")

@app.route("/dashboard")
def dashboard():
    print("Dashboard route is running!")
    if "user_id" not in session:
        return redirect(url_for("login"))

    cursor = mysql.connection.cursor()

    cursor.execute("SELECT COUNT(*) FROM equipments")
    total_equipment = cursor.fetchone()[0]

    cursor.execute("SELECT COUNT(*) FROM equipments WHERE status='Healthy'")
    healthy = cursor.fetchone()[0]

    cursor.execute("SELECT COUNT(*) FROM fault_reports")
    faults = cursor.fetchone()[0]

    cursor.execute("SELECT COUNT(*) FROM equipments WHERE status='Under Maintenance'")
    pending = cursor.fetchone()[0]

    cursor.close()

    print("Total Equipment:", total_equipment)
    print("Healthy:", healthy)
    print("Faults:", faults)
    print("Pending:", pending)

    return render_template(
    "dashboard.html",
    total_equipment=total_equipment,
    healthy=healthy,
    faults=faults,
    pending=pending,
    name=session["name"],
    role=session["role"]
)

        
@app.route("/logout")
def logout():
    session.clear()
    print("User logged out successfully.")
    return redirect(url_for("login"))

@app.route("/equipment")
def equipment():

    if "user_id" not in session:
        return redirect(url_for("login"))

    if session["role"] != "Admin":
        flash("Access Denied!", "danger")
        return redirect(url_for("dashboard"))

    return render_template(
        "equipment.html",
        name=session["name"],
        role=session["role"]
    )

@app.route("/view_equipment")
def view_equipment():

    if "user_id" not in session:
        return redirect(url_for("login"))

    if session["role"] != "Admin":
        flash("Access Denied!", "danger")
        return redirect(url_for("dashboard"))

    cur = mysql.connection.cursor()

    cur.execute("""
SELECT
    e.equip_id,
    e.equip_code,
    e.equip_name,
    e.equip_type,
    d.dept_name,
    e.manufacturer,
    e.installation_date,
    e.last_inspection_date,
    e.location,
    e.status
FROM equipments e
JOIN departments d
ON e.dept_id = d.dept_id
ORDER BY e.equip_name
""")

    equipments = cur.fetchall()

    cur.close()

    return render_template(
        "view_equipment.html",
        equipments=equipments
    )

@app.route("/add_equipment", methods=["GET", "POST"])
def add_equipment():

    if "user_id" not in session:
        return redirect(url_for("login"))

    if session["role"] != "Admin":
        flash("Access Denied!", "danger")
        return redirect(url_for("dashboard"))

    cur = mysql.connection.cursor()

    if request.method == "POST":

        equip_code = request.form["equip_code"]
        equip_name = request.form["equip_name"]
        equip_type = request.form["equip_type"]
        dept_id = request.form["dept_id"]
        manufacturer = request.form["manufacturer"]
        installation_date = request.form["installation_date"]
        last_inspection_date = request.form["last_inspection_date"]
        location = request.form["location"]
        status = request.form["status"]
        qr_code_path = request.form["qr_code_path"]

        cur.execute("""
            INSERT INTO equipments
            (
                equip_code,
                equip_name,
                equip_type,
                dept_id,
                manufacturer,
                installation_date,
                last_inspection_date,
                location,
                status,
                qr_code_path
            )

            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
        """,
        (
            equip_code,
            equip_name,
            equip_type,
            dept_id,
            manufacturer,
            installation_date,
            last_inspection_date,
            location,
            status,
            qr_code_path
        ))

        mysql.connection.commit()

        cur.close()

        return redirect(url_for("equipment"))

    cur.execute("SELECT dept_id, dept_name FROM departments")

    departments = cur.fetchall()

    cur.close()

    return render_template(
        "add_equipment.html",
        departments=departments
    )

@app.route("/edit_equipment/<int:id>", methods=["GET", "POST"])
def edit_equipment(id):

    if "user_id" not in session:
        return redirect(url_for("login"))

    if session["role"] != "Admin":
        flash("Access Denied!", "danger")
        return redirect(url_for("dashboard"))
    
    cur = mysql.connection.cursor()

    if request.method == "POST":

        cur.execute("""
            UPDATE equipments
            SET
                equip_code=%s,
                equip_name=%s,
                equip_type=%s,
                dept_id=%s,
                manufacturer=%s,
                installation_date=%s,
                last_inspection_date=%s,
                location=%s,
                status=%s,
                qr_code_path=%s
            WHERE equip_id=%s
        """,
        (
            request.form["equip_code"],
            request.form["equip_name"],
            request.form["equip_type"],
            request.form["dept_id"],
            request.form["manufacturer"],
            request.form["installation_date"],
            request.form["last_inspection_date"],
            request.form["location"],
            request.form["status"],
            request.form["qr_code_path"],
            id
        ))

        mysql.connection.commit()
        cur.close()

        return redirect(url_for("view_equipment"))

    cur.execute(
        "SELECT * FROM equipments WHERE equip_id=%s",
        (id,)
    )

    equipment = cur.fetchone()

    cur.execute(
        "SELECT dept_id, dept_name FROM departments"
    )

    departments = cur.fetchall()

    cur.close()

    return render_template(
        "edit_equipment.html",
        equipment=equipment,
        departments=departments
    )

@app.route("/deactivate_equipment")
def deactivate_equipment_page():

    if "user_id" not in session:
        return redirect(url_for("login"))
    if session["role"] != "Admin":
        flash("Access Denied!", "danger")
        return redirect(url_for("dashboard"))
    
    cur = mysql.connection.cursor()

    cur.execute("""
        SELECT
            equip_id,
            equip_code,
            equip_name,
            dept_id,
            location,
            status
        FROM equipments
    """)

    equipments = cur.fetchall()

    cur.close()

    return render_template(
        "deactivate_equipment.html",
        equipments=equipments
    )

@app.route("/deactivate_equipment/<int:id>", methods=["POST"])
def deactivate_equipment(id):

    if "user_id" not in session:
        return redirect(url_for("login"))

    if session["role"] != "Admin":
        flash("Access Denied!", "danger")
        return redirect(url_for("dashboard"))

    cur = mysql.connection.cursor()

    cur.execute("""
        UPDATE equipments
        SET status='Inactive'
        WHERE equip_id=%s
    """, (id,))

    mysql.connection.commit()

    cur.close()

    flash("Equipment has been deactivated successfully.", "success")

    return redirect(url_for("deactivate_equipment_page"))

@app.route("/inspection")
def inspection():

    if "user_id" not in session:
        return redirect(url_for("login"))

    if session["role"] != "Inspector":
        flash("Access Denied!", "danger")
        return redirect(url_for("dashboard"))

    cur = mysql.connection.cursor()

    cur.execute("""
        SELECT equip_id, equip_name
        FROM equipments
        WHERE status='Active'
    """)

    equipments = cur.fetchall()

    print("Equipment List:", equipments)

    cur.close()

    return render_template(
    "inspection_form.html",
    equipments=equipments,
    name=session["name"],
    role=session["role"]
)

@app.route("/save_inspection", methods=["POST"])
def save_inspection():

    if "user_id" not in session:
        return redirect(url_for("login"))

    cur= mysql.connection.cursor()

    equip_id = request.form["equip_id"]
    user_id = session["user_id"]

    inspection_date = request.form["inspection_date"]
    inspection_time = request.form["inspection_time"]

    temperature = float(request.form["temperature"] or 0)
    pressure = float(request.form["pressure"] or 0)
    vibration = float(request.form["vibration"] or 0)
    current = float(request.form["current"] or 0)
    voltage = float(request.form["voltage"] or 0)

    oil_level = float(request.form["oil_level"])
    # Oil Level Status
    if oil_level >= 70:
        oil_level_status = "Normal"
    else:
        oil_level_status = "Abnormal"
    oil_leakage = "Yes" if request.form.get("oil_leakage") else "No"
    water_leakage = "Yes" if request.form.get("water_leakage") else "No"
    rust = "Yes" if request.form.get("rust") else "No"
    abnormal_noise = "Yes" if request.form.get("abnormal_noise") else "No"
    smoke = "Yes" if request.form.get("smoke") else "No"
    loose_bolts = "Yes" if request.form.get("loose_bolts") else "No"
    physical_damage = "Yes" if request.form.get("physical_damage") else "No"

    remarks = request.form["remarks"]

    cur.execute("""
SELECT parameter_name,min_value,max_value
FROM equipments_parameter
WHERE equip_id=%s
""",(equip_id,))

    rows = cur.fetchall()

    print("Rows from DB:", rows)

    limits = {}

    for row in rows:
        limits[row[0]] = {
        "min": float(row[1]),
        "max": float(row[2])
    }

    print("Limits dictionary:", limits)

    # Temperature Status
    temperature_status = (
    "Normal"
    if limits["Temperature"]["min"] <= temperature <= limits["Temperature"]["max"]
    else "Abnormal"
    )

    # Pressure Status
    pressure_status = (
    "Normal"
    if limits["Pressure"]["min"] <= pressure <= limits["Pressure"]["max"]
    else "Abnormal"
    )

    # Vibration Status
    vibration_status = (
    "Normal"
    if limits["Vibration"]["min"] <= vibration <= limits["Vibration"]["max"]
    else "Abnormal"
    )

    # Current Status
    current_status = (
    "Normal"
    if limits["Current"]["min"] <= current <= limits["Current"]["max"]
    else "Abnormal"
    )

    # Voltage Status
    voltage_status = (
    "Normal"
    if limits["Voltage"]["min"] <= voltage <= limits["Voltage"]["max"]
    else "Abnormal"
    )

    health_score = 100

# Deduct marks for abnormal sensor values
    if temperature_status == "Abnormal":
        health_score -= 10

    if pressure_status == "Abnormal":
        health_score -= 10

    if vibration_status == "Abnormal":
        health_score -= 10

    if current_status == "Abnormal":
        health_score -= 10

    if voltage_status == "Abnormal":
        health_score -= 10

    if oil_level_status == "Abnormal":
        health_score -= 10

# Physical inspection checklist
    if oil_leakage == "Yes":
        health_score -= 10

    if water_leakage == "Yes":
        health_score -= 10

    if rust == "Yes":
        health_score -= 5

    if abnormal_noise == "Yes":
        health_score -= 10

    if smoke == "Yes":
        health_score -= 15

    if loose_bolts == "Yes":
        health_score -= 5

    if physical_damage == "Yes":
        health_score -= 15

    # Prevent negative score
    health_score = max(0, health_score)

    if health_score >= 90:
        overall_status = "Normal"

    elif health_score >= 70:
        overall_status = "Warning"

    else:
        overall_status = "Critical"

    # Update equipment status

    if overall_status == "Normal":
        equipment_status = "Active"

    elif overall_status == "Warning":
        equipment_status = "Active"

    else:
        equipment_status = "Under Maintenance"

    cur.execute("""
UPDATE equipments
SET
status=%s,
last_inspection_date=%s
WHERE equip_id=%s
""",
(
equipment_status,
inspection_date,
equip_id
    ))
    mysql.connection.commit()

    cur.execute("""
INSERT INTO inspection(
    equip_id,
    user_id,
    inspection_date,
    inspection_time,
    temperature,
    temperature_status,
    pressure,
    pressure_status,
    vibration,
    vibration_status,
    current,
    current_status,
    voltage,
    voltage_status,
    oil_level,
    oil_level_status,
    oil_leakage,
    water_leakage,
    rust,
    abnormal_noise,
    smoke,
    loose_bolts,
    physical_damage,
    overall_status,
    health_score,
    remarks
)
VALUES(
    %s,%s,%s,%s,
    %s,%s,
    %s,%s,
    %s,%s,
    %s,%s,
    %s,%s,
    %s,%s,
    %s,%s,%s,%s,%s,%s,%s,
    %s,%s,%s
)
""",
(
    equip_id,
    user_id,
    inspection_date,
    inspection_time,

    temperature,
    temperature_status,

    pressure,
    pressure_status,

    vibration,
    vibration_status,

    current,
    current_status,

    voltage,
    voltage_status,

    oil_level,
    oil_level_status,

    oil_leakage,
    water_leakage,
    rust,
    abnormal_noise,
    smoke,
    loose_bolts,
    physical_damage,

    overall_status,
    health_score,
    remarks
))

    mysql.connection.commit()
    insp_id = cur.lastrowid

    images = request.files.getlist("inspection_images")

    for image in images:

        if image and image.filename != "":

            filename = secure_filename(image.filename)

            image_path = os.path.join(
            "static/uploads/inspection_images",
            filename)

            image.save(image_path)

            db_path = "uploads/inspection_images/" + filename

            cur.execute("""
            INSERT INTO inspection_images
            (
            inspection_id,
            image_path
            )
            VALUES(%s,%s)
            """,
            (
            insp_id,
            db_path
            ))
        mysql.connection.commit()

    # Create Fault Report Automatically
    print("Overall Status:", overall_status)
    print("Health Score:", health_score)
    if overall_status != "Normal":
        print("Creating Fault Report...")
        if overall_status == "Critical":
            severity = "High"
        else:
            severity = "Medium"

    # Determine fault type
        fault_type = determine_fault_type(

    temperature_status,
    pressure_status,
    vibration_status,
    current_status,
    voltage_status,

    oil_leakage,
    water_leakage,
    rust,
    abnormal_noise,
    smoke,
    loose_bolts,
    physical_damage

)
    

    cur.execute("""
INSERT INTO fault_reports
(
    inspection_id,
    equip_id,
    user_id,
    fault_type,
    severity
)
VALUES(%s,%s,%s,%s,%s)
""",
(
    insp_id,
    equip_id,
    user_id,
    fault_type,
    severity
))
    print("Fault Report Inserted")
    mysql.connection.commit()

# ==========================
# Generate Recommendation
# ==========================

    if health_score >= 90:

        recommendation = "Continue routine inspection."

        priority = "Low"

    elif health_score >= 70:

        recommendation = "Schedule preventive maintenance."

        priority = "Medium"

    else:

        recommendation = "Immediate maintenance required. Inspect and repair the equipment."

        priority = "High"

    cur.execute("""
INSERT INTO maintenance_recommendation
(
    inspection_id,
    equip_id,
    recommendation_text,
    priority
)
VALUES(%s,%s,%s,%s)
""",
(
    insp_id,
    equip_id,
    recommendation,
    priority
))

    mysql.connection.commit()
    cur.close()

    flash("Inspection saved successfully!", "success")

#   return redirect(url_for("inspection"))

    if overall_status == "Normal":
        flash("Inspection completed successfully.", "success")
    else:
        flash("Fault detected. Fault report generated successfully.", "warning")

    return redirect(url_for("dashboard"))

@app.route("/fault_reports")
def fault_reports():

    if "user_id" not in session:
        return redirect(url_for("login"))

    cur = mysql.connection.cursor(MySQLdb.cursors.DictCursor)

    # Dashboard Cards
    cur.execute("SELECT COUNT(*) AS total FROM fault_reports")
    total_faults = cur.fetchone()["total"]

    cur.execute("SELECT COUNT(*) AS total FROM fault_reports WHERE status='Open'")
    pending = cur.fetchone()["total"]

    cur.execute("SELECT COUNT(*) AS total FROM fault_reports WHERE status='In Progress'")
    in_progress = cur.fetchone()["total"]

    cur.execute("SELECT COUNT(*) AS total FROM fault_reports WHERE status='Completed'")
    completed = cur.fetchone()["total"]

    # Fault Report List
    cur.execute("""
        SELECT
            f.fault_id,
            e.equip_name,
            u.name,
            f.fault_type,
            f.severity,
            f.status,
            f.reported_at
        FROM fault_reports f
        JOIN equipments e
            ON f.equip_id = e.equip_id
        JOIN users u
            ON f.user_id = u.user_id
        ORDER BY f.reported_at DESC
    """)

    reports = cur.fetchall()
    print(reports)
    cur.close()

    return render_template(
    "fault_reports.html",
    reports=reports,
    total_faults=total_faults,
    pending=pending,
    in_progress=in_progress,
    completed=completed,
    name=session["name"],
    role=session["role"]
)

@app.route("/view_fault/<int:fault_id>")
def view_fault(fault_id):

    if "user_id" not in session:
        return redirect(url_for("login"))

    cur = mysql.connection.cursor(MySQLdb.cursors.DictCursor)

    cur.execute("""
        SELECT
            f.fault_id,
            f.inspection_id,
            f.equip_id,
            e.equip_name,
            f.user_id,
            u.name,
            f.fault_type,
            f.severity,
            f.status,
            f.reported_at
        FROM fault_reports f

        JOIN equipments e
            ON f.equip_id = e.equip_id

        JOIN users u
            ON f.user_id = u.user_id

        WHERE f.fault_id=%s
    """, (fault_id,))

    fault = cur.fetchone()
    cur.execute("""
SELECT
    i.temperature,
    i.pressure,
    i.vibration,
    i.current,
    i.voltage,
    i.oil_level,
    i.oil_leakage,
    i.water_leakage,
    i.rust,
    i.abnormal_noise,
    i.smoke,
    i.loose_bolts,
    i.physical_damage
FROM inspection i
WHERE i.inspection_id=%s
""", (fault["inspection_id"],))

    inspection = cur.fetchone()

    # AI Recommendation
    ai_recommendation = generate_ai_recommendation(
    inspection,
    fault
)

    cur.close()

    return render_template(
    "faultreport2.html",
    fault=fault,
    ai_recommendation=ai_recommendation,
    name=session["name"],
    role=session["role"]
)

@app.route("/update_fault/<int:fault_id>", methods=["POST"])
def update_fault(fault_id):

    if "user_id" not in session:
        return redirect(url_for("login"))

    status = request.form["status"]

    cur = mysql.connection.cursor()

    cur.execute("""
        UPDATE fault_reports
        SET status=%s
        WHERE fault_id=%s
    """, (status, fault_id))

    if status == "In Progress":

        cur.execute("""
    UPDATE equipments
    SET status='Under Maintenance'
    WHERE equip_id=(
        SELECT equip_id
        FROM fault_reports
        WHERE fault_id=%s
    )
    """, (fault_id,))
        
    mysql.connection.commit()

    cur.close()

    flash("Fault status updated successfully!", "success")

    # If maintenance work has started or completed,
    # send the engineer to the maintenance page.
    if status in ["In Progress", "Completed"]:
        return redirect(url_for("update_maintenance", fault_id=fault_id))

    return redirect(url_for("view_fault", fault_id=fault_id))

@app.route("/update_maintenance/<int:fault_id>", methods=["GET", "POST"])
def update_maintenance(fault_id):

    if "user_id" not in session:
        return redirect(url_for("login"))

    cur = mysql.connection.cursor(MySQLdb.cursors.DictCursor)

    # =========================
    # Save Maintenance
    # =========================
    if request.method == "POST":

        maintenance_date = request.form["maintenance_date"]
        repair_action = request.form["repair_action"]
        next_maintenance_date = request.form["next_maintenance_date"]
        remarks = request.form["remarks"]
        status = request.form["status"]

        # Get fault information
        cur.execute("""
            SELECT equip_id, user_id
            FROM fault_reports
            WHERE fault_id=%s
        """, (fault_id,))

        fault = cur.fetchone()

        equip_id = fault["equip_id"]
        user_id = fault["user_id"]

        # Insert maintenance record
        cur.execute("""
INSERT INTO maintenance_records
(
    user_id,
    fault_id,
    equip_id,
    maintenance_date,
    repair_action,
    status,
    next_maintenance_date,
    remarks
)
VALUES(%s,%s,%s,%s,%s,%s,%s,%s)
""",
(
    user_id,
    fault_id,
    equip_id,
    maintenance_date,
    repair_action,
    status,
    next_maintenance_date,
    remarks
))

        # If maintenance is completed
        if status == "Completed":

    # Update fault report
            cur.execute("""
        UPDATE fault_reports
        SET status='Completed'
        WHERE fault_id=%s
    """, (fault_id,))

    # Update equipment status
            cur.execute("""
        UPDATE equipments
        SET status='Active'
        WHERE equip_id=%s
    """, (equip_id,))

        else:

    # If maintenance is still pending or in progress,
    # update only the fault status
            cur.execute("""
        UPDATE fault_reports
        SET status=%s
        WHERE fault_id=%s
    """, (status, fault_id))

        

        mysql.connection.commit()

        if status == "Completed":

            cur.execute("""
    UPDATE equipments
    SET status='Active'
    WHERE equip_id=%s
    """, (equip_id,))

        cur.close()

        flash("Maintenance record saved successfully.", "success")

        return redirect(url_for("maintenance"))

    # =========================
    # Display Fault Details
    # =========================

    cur.execute("""
        SELECT
            f.*,
            e.equip_name,
            u.name
        FROM fault_reports f

        JOIN equipments e
            ON f.equip_id=e.equip_id

        JOIN users u
            ON f.user_id=u.user_id

        WHERE f.fault_id=%s
    """,
    (fault_id,))

    fault = cur.fetchone()

    cur.close()

    return render_template(
        "faultreport2.html",
        fault=fault,
        name=session["name"],
        role=session["role"]
    )

@app.route("/maintenance")
def maintenance():
    if "user_id" not in session:
        return redirect(url_for("login"))

    cur = mysql.connection.cursor()

    cur.execute("""
    SELECT
        m.maintenance_id,
        e.equip_name,
        u.name,
        m.maintenance_date,
        m.status
        FROM maintenance_records m
        JOIN equipments e
        ON m.equip_id = e.equip_id
        JOIN users u
        ON m.user_id = u.user_id
        ORDER BY m.maintenance_date DESC
        """)

    maintenance_records = cur.fetchall()

   
    # Total Maintenance Records
    cur.execute("SELECT COUNT(*) FROM maintenance_records")
    total_records = cur.fetchone()[0]

# Pending
    cur.execute("""
SELECT COUNT(*)
FROM maintenance_records
WHERE status='Pending'
""")
    pending = cur.fetchone()[0]

# In Progress
    cur.execute("""
SELECT COUNT(*)
FROM maintenance_records
WHERE status='In Progress'
""")
    in_progress = cur.fetchone()[0]

# Completed
    cur.execute("""
SELECT COUNT(*)
FROM maintenance_records
WHERE status='Completed'
""")
    completed = cur.fetchone()[0]
    cur.close()

    return render_template(
       "maintenance.html",
       maintenance_records=maintenance_records,
       total_records=total_records,
       pending=pending,
       in_progress=in_progress,
       completed=completed,
       name=session["name"],
       role=session["role"]
       )

@app.route("/maintenance_prediction")
def maintenance_prediction():

    if "user_id" not in session:
        return redirect(url_for("login"))

    cur = mysql.connection.cursor(MySQLdb.cursors.DictCursor)

    cur.execute("""
    SELECT
        i.inspection_id,
        e.equip_name,
        i.health_score,
        i.overall_status,
        f.fault_type,
        f.severity,
        f.status
    FROM inspection i

    LEFT JOIN fault_reports f
        ON i.inspection_id=f.inspection_id

    JOIN equipments e
        ON i.equip_id=e.equip_id

    ORDER BY i.inspection_date DESC
    """)

    inspections = cur.fetchall()

    cur.close()

    return render_template(
        "maintenance_prediction.html",
        inspections=inspections,
        name=session["name"],
        role=session["role"]
    )

@app.route("/prediction/<int:inspection_id>")
def prediction(inspection_id):

    if "user_id" not in session:
        return redirect(url_for("login"))

    return render_template(
        "prediction_ai.html",
        name=session["name"],
        role=session["role"]
    )



if __name__ =='__main__':
    app.run(debug=True)