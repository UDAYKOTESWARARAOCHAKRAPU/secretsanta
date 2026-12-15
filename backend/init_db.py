"""Create the Secret Santa tables in the database from DB_CONNECTION_STRING and seed the admin account.
Safe to run more than once: existing tables and data are left untouched."""
from app import create_app

if __name__ == "__main__":
    create_app()
    print("Database ready: tables created (if missing) and initial admin account present.")
