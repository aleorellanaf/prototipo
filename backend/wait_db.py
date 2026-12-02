"""Espera a que SQL Server acepte conexiones y crea la base AraucaniaAGR si no existe."""
import os, sys, time
import pyodbc

for i in range(40):
    try:
        cx = pyodbc.connect(os.environ["MSSQL_MASTER_CONN"], autocommit=True, timeout=5)
        cx.cursor().execute("IF DB_ID('AraucaniaAGR') IS NULL CREATE DATABASE AraucaniaAGR")
        print("SQL Server listo; base AraucaniaAGR disponible."); sys.exit(0)
    except Exception as e:
        print(f"Esperando SQL Server ({i + 1}/40)...", str(e)[:80]); time.sleep(4)
sys.exit("No fue posible conectar con SQL Server.")
