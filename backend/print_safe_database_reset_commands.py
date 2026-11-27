"""
DESTRUCTIVE RESET HELPER — run only after making a backup and confirming the database name.
This script deliberately does NOT execute DROP DATABASE. It prints safe MySQL commands.
"""
from pathlib import Path
import os
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent / ".env")
name = os.getenv("MYSQL_DATABASE", "")
user = os.getenv("MYSQL_USER", "")
host = os.getenv("MYSQL_HOST", "127.0.0.1")
port = os.getenv("MYSQL_PORT", "3306")
if not name or not user:
    raise SystemExit("Set MYSQL_DATABASE and MYSQL_USER in backend/.env first.")
if name.lower() in {"mysql", "sys", "information_schema", "performance_schema"}:
    raise SystemExit("Refusing to target a system database.")
print("TARGET DATABASE:", name)
print("BACKUP FIRST:")
print(f'mysqldump -h {host} -P {port} -u {user} -p --databases {name} > starvedic_backup.sql')
print("\nONLY AFTER VERIFYING THE BACKUP, manually run in MySQL:")
print(f"DROP DATABASE `{name}`;")
print(f"CREATE DATABASE `{name}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;")
print("\nThen run: python manage.py migrate")
print("This helper does not delete anything.")
