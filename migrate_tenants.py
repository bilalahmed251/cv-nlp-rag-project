"""Safe, one-time migration for tenant ownership in incidents.db."""
import argparse
import os
import sqlite3

def migrate(db_path="incidents.db"):
    if not os.path.exists(db_path):
        raise FileNotFoundError(f"Database not found: {db_path}")

    conn = sqlite3.connect(db_path)
    try:
        conn.execute("PRAGMA foreign_keys = OFF")
        conn.execute("BEGIN IMMEDIATE")

        # 1. Create tenants table
        conn.execute("""
            CREATE TABLE IF NOT EXISTS tenants (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                company_name TEXT NOT NULL UNIQUE,
                created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                status TEXT NOT NULL DEFAULT 'ACTIVE'
            )
        """)

        # 2. Seed initial Demo Tenant (id = 1)
        conn.execute("""
            INSERT OR IGNORE INTO tenants (id, company_name)
            VALUES (1, 'Demo Construction Company')
        """)

        # 3. Create users table
        conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tenant_id INTEGER NOT NULL REFERENCES tenants(id),
                email TEXT NOT NULL UNIQUE,
                password_hash TEXT,
                role TEXT NOT NULL DEFAULT 'Safety Officer',
                created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # 4. Check existing columns of continuous_incidents_v2
        cursor = conn.cursor()
        cursor.execute("PRAGMA table_info(continuous_incidents_v2)")
        existing_cols = [col[1] for col in cursor.fetchall()]

        # 5. Add tenant_id if not present
        if 'tenant_id' not in existing_cols:
            print("[Migration] Adding tenant_id column to continuous_incidents_v2...")
            conn.execute("ALTER TABLE continuous_incidents_v2 ADD COLUMN tenant_id INTEGER DEFAULT 1 REFERENCES tenants(id)")
        
        # 6. Add reviewed_by if not present
        if 'reviewed_by' not in existing_cols:
            print("[Migration] Adding reviewed_by column to continuous_incidents_v2...")
            conn.execute("ALTER TABLE continuous_incidents_v2 ADD COLUMN reviewed_by INTEGER REFERENCES users(id)")

        # 7. Ensure all legacy/null rows belong to Tenant 1
        cur = conn.execute("UPDATE continuous_incidents_v2 SET tenant_id = 1 WHERE tenant_id IS NULL")
        migrated_count = cur.rowcount

        conn.commit()
        conn.execute("PRAGMA foreign_keys = ON")

        cursor.execute("SELECT COUNT(*) FROM continuous_incidents_v2 WHERE tenant_id = 1")
        total_tenant_1 = cursor.fetchone()[0]

        print("Migration successful!")
        print("Tenant ID: 1")
        print("Company: Demo Construction Company")
        print(f"Existing incidents assigned: {total_tenant_1}")
        print("No user accounts created.")
        return True

    except Exception as e:
        conn.rollback()
        print(f"❌ Migration failed and was rolled back: {e}")
        raise e
    finally:
        conn.close()

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Migrate incidents.db for tenant isolation")
    parser.add_argument("--db", default="incidents.db", help="Path to SQLite database")
    args = parser.parse_args()
    migrate(args.db)
