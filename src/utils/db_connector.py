"""
Reusable MySQL connection helper.
Mirrors the pattern used in secrets_loader.py: read credentials from .env,
fail loudly and clearly if something required is missing, and hand back
a ready-to-use connection object.
"""

import os
import mysql.connector
from mysql.connector import Error
from dotenv import load_dotenv

load_dotenv()

# Used only when the matching variable is missing or blank in .env.
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 3306
DEFAULT_DATABASE = "india_air_quality"


def get_connection():
    """
    Opens and returns a new MySQL connection using credentials from .env.
    Raises a clear error immediately if required env vars are missing,
    or if the connection itself fails (wrong password, server down, etc.)
    rather than letting a caller hit a confusing error later.
    """
    user = os.getenv("MYSQL_USER")
    password = os.getenv("MYSQL_PASSWORD")

    if not user or not password:
        raise EnvironmentError(
            "MYSQL_USER and/or MYSQL_PASSWORD not found in .env. "
            "Add them before running any database scripts."
        )

    host = os.getenv("MYSQL_HOST") or DEFAULT_HOST
    database = os.getenv("MYSQL_DATABASE") or DEFAULT_DATABASE
    try:
        port = int(os.getenv("MYSQL_PORT") or DEFAULT_PORT)
    except ValueError:
        raise EnvironmentError("MYSQL_PORT in .env must be a number, for example 3306.")

    try:
        connection = mysql.connector.connect(
            host=host,
            port=port,
            database=database,
            user=user,
            password=password,
        )
        return connection
    except Error as e:
        raise ConnectionError(f"Failed to connect to MySQL ({host}:{port}/{database}): {e}")