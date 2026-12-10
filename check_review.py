# 1️⃣  Log in – obtain a JWT
import json, requests, sqlite3, os, sys

BASE_URL = "http://localhost:8000"

import getpass

login_payload = {
    "email": input("ba6503833@gmail.com").strip(),
    "password": getpass.getpass("Bahmed103.")
}
login_resp = requests.post(f"{BASE_URL}/api/auth/login", json=login_payload)
if login_resp.status_code != 200:
    print("❌ Login failed:", login_resp.status_code, login_resp.text)
    sys.exit(1)

jwt = login_resp.json()["access_token"].strip()
print(f"✅ Logged in – token length {len(jwt)}")

# -------------------------------------------------
# 2️⃣  Query the database for the incident you reviewed
# -------------------------------------------------
# NOTE: the SQLite file is **incidents.db**, not database.db
db_path = r"C:\Users\ba650\Downloads\CV NLP RAG Project\incidents.db"
if not os.path.isfile(db_path):
    print(f"❌ DB file not found at {db_path}")
    sys.exit(1)

incident_id = 17   # <-- the incident you just reviewed
conn = sqlite3.connect(db_path)
cur = conn.cursor()
cur.execute(
    """
    SELECT id, review_status, reviewed_by, reviewed_at
    FROM continuous_incidents_v2
    WHERE id = ?
    """,
    (incident_id,)
)
row = cur.fetchone()
conn.close()

if row is None:
    print(f"❌ No incident with id {incident_id}")
else:
    print("\n--- DB row for incident", incident_id, "---")
    print(f"ID           : {row[0]}")
    print(f"Status       : {row[1]}")
    print(f"Reviewed By  : {row[2]}")
    print(f"Reviewed At  : {row[3]}")