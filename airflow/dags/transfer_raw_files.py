"""One-off DAG: loads the raw tables exported from the old Snowflake account (transfer/*.csv) into
the new account. Trigger it manually, once.

Each CSV is uploaded to its table's stage (PUT, compressed automatically), then loaded with a
single COPY INTO: much faster than row-by-row inserts for files this size. The JSON payloads span
several lines inside quotes, which the CSV file format handles.

The transfer folder is mounted in the containers at /opt/airflow/transfer (docker-compose.yaml).
"""

from datetime import datetime

from airflow.decorators import dag, task
from airflow.providers.snowflake.hooks.snowflake import SnowflakeHook


SNOWFLAKE_CONN_ID = "snowflake_conn_25"
TRANSFER_DIR = "/opt/airflow/transfer"
TABLES = ["GAMES_RAW", "GAMES_PBP_RAW", "GAMES_SHIFTS_RAW"]


@dag(schedule=None, start_date=datetime(2026, 1, 1), catchup=False, tags=["one-off"])
def transfer_raw_files():

    @task
    def load_table(table: str):
        conn = SnowflakeHook(snowflake_conn_id=SNOWFLAKE_CONN_ID).get_conn()
        cursor = conn.cursor()
        # The tables already exist in the new account
        statements = [
            f"PUT file://{TRANSFER_DIR}/{table}.csv @NHL_RAW.RAW.%{table} OVERWRITE = TRUE",
            f"""COPY INTO NHL_RAW.RAW.{table} (raw_payload, fetched_at)
                FROM (SELECT PARSE_JSON($1), $2 FROM @NHL_RAW.RAW.%{table})
                FILE_FORMAT = (TYPE = CSV SKIP_HEADER = 1 FIELD_OPTIONALLY_ENCLOSED_BY = '"')""",
        ]
        for sql in statements:
            print(cursor.execute(sql).fetchall())
        cursor.close()
        conn.close()

    load_table.expand(table=TABLES)


transfer_raw_files()
