import getpass
import database
import auth

email = "tenant2-test@example.com"
password = getpass.getpass("Enter new password (minimum 12 characters): ")

if len(password) < 12:
    raise SystemExit("Password must be at least 12 characters.")

password_hash = auth.hash_password(password)

conn = database.get_db_connection()
try:
    cur = conn.execute(
        """
        UPDATE users
        SET password_hash = ?
        WHERE email = ? AND tenant_id = ?
        """,
        (password_hash, email, 2),
    )
    conn.commit()

    if cur.rowcount == 1:
        print("Password updated successfully.")
    else:
        print("User not found. No changes made.")
finally:
    conn.close()
# Bilalahmed103!