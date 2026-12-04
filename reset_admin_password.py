import database, auth

def reset_password(email: str, new_password: str) -> bool:
    conn = database.get_db_connection()
    user = conn.execute("SELECT id FROM users WHERE LOWER(email) = ?", (email.lower(),)).fetchone()
    if not user:
        print("ACCOUNT NOT FOUND")
        conn.close()
        return False
    hashed = auth.hash_password(new_password)
    conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (hashed, user[0]))
    conn.commit()
    conn.close()
    print(f"Password updated for {email}")
    return True

if __name__ == "__main__":
    # NEW password must be at least 12 characters. Change if desired.
    EMAIL = "ba6503833@gmail.com"
    NEW_PASSWORD = "TempPass12345!"  # <-- you can edit this after the script runs
    reset_password(EMAIL, NEW_PASSWORD)
