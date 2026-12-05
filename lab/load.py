"""R3 · A1's clean tables into Postgres, with `copy`: one statement per file, not one insert per
row, and the five files in one transaction, so a file that fails leaves nothing half loaded.
"""

from pathlib import Path

import psycopg
from psycopg import sql
from psycopg.rows import tuple_row

from . import config

#: Table → file, in an order where every reference exists before what points at it.
FILES = {
    "hospital": "hospitals.csv",
    "patient": "patients.csv",
    "sample": "samples.csv",
    "test": "tests.csv",
    "staff": "staff.csv",
}


def copy_file(conn: psycopg.Connection, table: str, path: Path) -> None:
    """`path` into `lab.<table>` with `copy … from stdin (format csv, header)`, the columns named
    from the file's header (staff.csv has no token_hash; the order is the file's, not the table's).
    A table or column name is an identifier: it goes in with sql.Identifier, never with %s or an f-string."""
    with path.open(encoding="utf-8-sig") as file:
        columns = file.readline().strip().split(",")
    statement = sql.SQL("copy {} ({}) from stdin (format csv, header)").format(
        sql.Identifier("lab", table), sql.SQL(", ").join(map(sql.Identifier, columns))
    )
    with conn.cursor() as cur, cur.copy(statement) as copy, path.open("rb") as file:
        while block := file.read(1 << 16):
            copy.write(block)


def counts(conn: psycopg.Connection) -> dict[str, int]:
    """Rows per table, as {"hospital": 3, …}."""
    with conn.cursor(row_factory=tuple_row) as cur:
        return {
            table: cur.execute(sql.SQL("select count(*) from {}").format(sql.Identifier("lab", table))).fetchone()[0]
            for table in FILES
        }


def load(conn: psycopg.Connection, data: Path = config.DATA) -> dict[str, int]:
    """Empty the tables and load the five files, all in one transaction; the counts after.
    Run twice, it gives the same counts: a load is not an append."""
    # lab.report points at sample and staff: emptied with them, or truncate refuses.
    tables = sql.SQL(", ").join(sql.Identifier("lab", table) for table in [*FILES, "report"])
    with conn.transaction():
        conn.execute(sql.SQL("truncate {}").format(tables))
        for table, name in FILES.items():
            copy_file(conn, table, data / name)
    return counts(conn)
