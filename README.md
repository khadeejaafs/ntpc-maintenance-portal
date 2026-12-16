# NTPC Equipment Maintenance Portal

A predictive maintenance web portal I built during my internship at **NTPC Bongaigaon**.
It replaces manual paper records for equipment inspection and maintenance, and uses a
**Random Forest machine learning model** to recommend the right maintenance action
before a fault turns into a breakdown.

## What it does

- **Digital inspection records:** inspectors enter sensor readings (temperature, pressure,
  vibration, current, voltage, oil level) and a physical checklist. The portal checks each
  reading against the equipment's safe operating limits and calculates a health score.
- **Automatic fault reports:** if an inspection is abnormal, a fault report is created
  automatically with its severity.
- **AI maintenance recommendation:** the Random Forest model predicts the most likely
  maintenance action (for example *Replace Bearing* or *Electrical Inspection*), with a
  confidence score and recommended checks.
- **Maintenance history:** engineers log repair work, and anyone can see what maintenance
  was done on each machine and when the next one is due.
- **Dashboards and reports:** live equipment status, open faults, health trends and
  plant-wide charts for management.

## User roles

| Role | Access |
|---|---|
| Admin | Manage equipment, operating limits and user accounts; full access |
| Inspector | Record inspections and upload equipment photos |
| Maintenance Engineer | Attend faults, update status and log maintenance work |
| Plant Manager | View dashboards, reports and analytics |

New users can sign up, and an Admin approves their account before they can log in.

## Tech stack

- **Backend:** Python, Flask
- **Database:** MySQL
- **Machine learning:** scikit-learn (Random Forest), pandas
- **Frontend:** HTML, Bootstrap 5, Chart.js

## What I learned

- Hands-on web development with Python and Flask
- Designing and working with a MySQL database
- Training a machine learning model and connecting it to a live web application
- Role-based access control and a real-world maintenance workflow

## How to run it

1. Clone the repository and create a virtual environment:
   ```
   python -m venv venv
   venv\Scripts\activate
   pip install -r requirements.txt
   ```
2. Create a MySQL database named `NTPC` with the required tables.
3. Copy `config.example.py` to `config.py` and fill in your MySQL password and a secret key.
4. Start the app:
   ```
   python app.py
   ```
5. Open http://localhost:5000 in your browser.

## Future plans

- Train the model on more data to make predictions more accurate
- A live equipment status section, so everyone can see the condition of all equipment
  and upcoming maintenance needs at any time
- Let staff add new equipment requirements directly through the website
- Keep improving and extending the portal

## Note

The model was trained on a sample dataset, not on real NTPC plant data.
