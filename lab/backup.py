"""R10 · The database's copy, in RustFS: every table as CSV under `<stamp>/`, and a manifest.json
with each table's rows and SHA-256. Made as ecb_backup, which reads everything (bypassrls).

    uv run python -m lab.backup                  # a copy now (ECB_BACKUP_URL, ECB_BACKUP_S3_*)
    uv run python -m lab.backup restore [STAMP]  # into a new database ecb_restore, checked (superuser)

A copy that is never restored is a hope, not a copy: restore() checks every table against the manifest.
"""

import hashlib
import json
import os
import sys
from datetime import UTC, datetime

import psycopg
from psycopg import sql

from . import config, storage
from .load import FILES

TABLES = [*FILES, "report"]


def bucket() -> str:
    return os.environ.get("ECB_BACKUP_BUCKET", "ecb-backup")


def stamp_now() -> str:
    return datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")


def dump(conn: psycopg.Connection, s3, stamp: str) -> dict:
    """Every table of TABLES to `<stamp>/<table>.csv` (copy … to stdout, csv with header), then
    `<stamp>/manifest.json`: {"stamp": …, "tables": {table: {"rows": n, "sha256": hex}}}.

    - `row_security = off`: a role that RLS would filter gets an error, not a partial copy that
      looks whole (what pg_dump does).
    - One read-only repeatable read transaction: every table from the same instant."""
    conn.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
    conn.read_only = True
    files: dict[str, bytes] = {}
    tables: dict[str, dict] = {}
    # Everything is read first, then written: a copy that fails while reading leaves nothing in RustFS.
    with conn.transaction(), conn.cursor() as cur:
        cur.execute("set local row_security = off")
        for table in TABLES:
            name = sql.Identifier("lab", table)
            data = bytearray()
            with cur.copy(sql.SQL("copy {} to stdout (format csv, header)").format(name)) as copy:
                for block in copy:
                    data += block
            rows = cur.execute(sql.SQL("select count(*) from {}").format(name)).fetchone()[0]
            files[table] = bytes(data)
            tables[table] = {"rows": rows, "sha256": hashlib.sha256(data).hexdigest()}
    for table, data in files.items():
        s3.put_object(Bucket=bucket(), Key=f"{stamp}/{table}.csv", Body=data, ContentType="text/csv")
    manifest = {"stamp": stamp, "tables": tables}
    # Last: the manifest is what makes the folder a whole copy (latest()).
    s3.put_object(
        Bucket=bucket(),
        Key=f"{stamp}/manifest.json",
        Body=json.dumps(manifest, indent=2).encode(),
        ContentType="application/json",
    )
    return manifest


def latest(s3) -> str:
    """The newest whole copy: the newest stamp (a "folder" at the bucket's root, a listing with
    Delimiter="/") that has its manifest.json. The manifest is written last, so a copy that
    failed halfway has CSVs and no manifest, and is not a copy."""
    stamps = [
        prefix["Prefix"].rstrip("/")
        for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket(), Delimiter="/")
        for prefix in page.get("CommonPrefixes", [])
    ]
    for stamp in sorted(stamps, reverse=True):
        if s3.list_objects_v2(Bucket=bucket(), Prefix=f"{stamp}/manifest.json", MaxKeys=1).get("KeyCount"):
            return stamp
    raise LookupError(f"no whole copy in {bucket()}")


def restore(conn: psycopg.Connection, s3, stamp: str) -> dict[str, int]:
    """The copy `stamp` into the (empty) database `conn` is connected to, in one transaction;
    each file's SHA-256 and each table's rows checked against the manifest (ValueError if not).
    Returns the rows per table."""
    manifest = json.loads(s3.get_object(Bucket=bucket(), Key=f"{stamp}/manifest.json")["Body"].read())
    expected = manifest["tables"]
    # Every file checked before a single row goes in.
    files = {}
    for table in TABLES:
        key = f"{stamp}/{table}.csv"
        if table not in expected:
            raise ValueError(f"{key} is not in the manifest")
        data = s3.get_object(Bucket=bucket(), Key=key)["Body"].read()
        if hashlib.sha256(data).hexdigest() != expected[table]["sha256"]:
            raise ValueError(f"{key} is not the file that was copied (SHA-256)")
        files[table] = data
    restored = {}
    with conn.transaction(), conn.cursor() as cur:
        for table, data in files.items():  # TABLES' order: what a row points at is there before it
            name = sql.Identifier("lab", table)
            header = data.split(b"\n", 1)[0].decode().strip().split(",")
            columns = sql.SQL(", ").join(map(sql.Identifier, header))
            with cur.copy(sql.SQL("copy {} ({}) from stdin (format csv, header)").format(name, columns)) as copy:
                copy.write(data)
            restored[table] = cur.execute(sql.SQL("select count(*) from {}").format(name)).fetchone()[0]
            if restored[table] != expected[table]["rows"]:
                raise ValueError(
                    f"{stamp}/{table}.csv: {restored[table]} rows, the manifest says {expected[table]['rows']}"
                )
    return restored


def main(argv: list[str]) -> None:
    config.load_dotenv()
    s3 = storage.client("ECB_BACKUP_S3")
    if argv[:1] == ["restore"]:
        from . import setup

        stamp = argv[1] if len(argv) > 1 else latest(s3)
        setup.create("ecb_restore")
        with setup.admin("ecb_restore") as conn:
            print(stamp, restore(conn, s3, stamp))
        return
    with psycopg.connect(config.need("ECB_BACKUP_URL")) as conn:
        manifest = dump(conn, s3, stamp_now())
    print(manifest["stamp"], {table: entry["rows"] for table, entry in manifest["tables"].items()})


if __name__ == "__main__":
    main(sys.argv[1:])
