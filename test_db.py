import pyodbc

connection_string = (
    "DRIVER={ODBC Driver 17 for SQL Server};"
    "SERVER=VARALAKSHMI\\SQLEXPRESS;"
    "DATABASE=master;"
    "Trusted_Connection=yes;"
    "TrustServerCertificate=yes;"
)

try:
    conn = pyodbc.connect(connection_string, timeout=10)
    cursor = conn.cursor()

    cursor.execute("""
        SELECT
            SUSER_SNAME(),
            DB_NAME(),
            HAS_DBACCESS('Adaptive_AI')
    """)

    print("Connection successful!")
    print("SQL Server details:", cursor.fetchone())

    conn.close()

except Exception as e:
    print("Connection failed:", e)