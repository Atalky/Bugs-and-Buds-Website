"""Gives the tests their own database, so they never write to the one in .env.

pytest loads this file before the test modules, so DATABASE_URL is already
changed by the time app.database reads it.
"""
import os

from dotenv import load_dotenv
from sqlalchemy import create_engine, make_url, text

load_dotenv()

app_url = make_url(os.environ["DATABASE_URL"].replace("postgres://", "postgresql://", 1))
test_url = app_url.set(database=f"{app_url.database}_test")

# Start from an empty database each run, so model changes are always picked up.
# CREATE/DROP DATABASE can't run inside a transaction, hence AUTOCOMMIT.
admin_engine = create_engine(app_url, isolation_level="AUTOCOMMIT")
with admin_engine.connect() as connection:
    connection.execute(text(f'DROP DATABASE IF EXISTS "{test_url.database}"'))
    connection.execute(text(f'CREATE DATABASE "{test_url.database}"'))
admin_engine.dispose()

os.environ["DATABASE_URL"] = test_url.render_as_string(hide_password=False)
