import sqlite3
from getpass import getpass
import database
import auth

def create_initial_admin():
    """Create a one‑time admin user.

    - Prompts for email and password (hidden input).
    - Validates email format and password length (>=12).
    - Ensures the `users` table is empty before proceeding.
    - Stores the password as an Argon2 hash.
    - Assigns the admin to tenant ID 1 with role "admin" and active status.
    """
    email = input("Admin email: ").strip().lower()
    if not email or "@" not in email:
        print("Invalid email.")
        return

    password = getpass("Create password (minimum 12 characters): ")
    confirm_password = getpass("Confirm password: ")
    if password != confirm_password:
        print("Passwords do not match.")
        return
    if len(password) < 12:
        print("Password must contain at least 12 characters.")
        return

    conn = database.get_db_connection()
    try:
        # Bootstrap only on an empty users table.
        user_count = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        if user_count > 0:
            print("Admin bootstrap blocked: users already exist.")
            return

        # Hash the password using Argon2 via the auth helper.
        password_hash = auth.password_hasher.hash(password)
        # Insert the admin user. Assuming tenant_id 1 exists and role column is present.
        conn.execute(
            "INSERT INTO users (tenant_id, email, password_hash, role) VALUES (?, ?, ?, ?)",
            (1, email, password_hash, "admin"),
        )
        conn.commit()
        print("Admin account created successfully.")
    finally:
        conn.close()

if __name__ == "__main__":
    create_initial_admin()
