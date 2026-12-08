"""R8 · The network's server: every route is one request of lab.db, so what a person sees and
may write is decided by the database (privileges, column privileges, policies), not here.

    uv run oxid-server server.py --runtime cpython          # http://127.0.0.1:8000

Not one route answers anything the database did not let the person read: a query never asks
for a column the person's group cannot read, and a sample the policy hides is 404, as if it
did not exist (a 403 would tell that it does).
"""

import hashlib
from dataclasses import asdict

from oxid_server import App, HTTPError, Response
from psycopg import sql

from lab import config, db, storage

config.load_dotenv()
app = App(title="ecb-lab-server")
S3 = storage.client()

ORGANISMS = ("ECO", "KPN", "PAE", "SAU", "EFA")

#: Below this many tests a rate is not published (A1's R11): None, with its n.
MIN_N = 30

#: The patient's columns each group may read (3_privileges.sql); select * would fail for a microbiologist.
PATIENT_COLUMNS = {
    "clinician": "p.code, p.given_name, p.family_name, p.birth_date, p.sex",
    "microbiologist": "p.code, p.birth_date, p.sex",
}


def visible(conn, sample_id: str) -> dict:
    """The sample if the person may see it; 404 otherwise, the same answer whether it exists or not."""
    row = conn.execute("select * from lab.sample where id = %s", [sample_id]).fetchone()
    if row is None:
        raise HTTPError(404, f"no such sample: {sample_id}")
    return row


@app.get("/api/me")
async def me(headers):
    """Who the token is: login, role, hospital (null for a microbiologist)."""
    with db.request(headers.get("authorization")) as (_conn, person):
        return asdict(person)


@app.get("/api/samples")
async def samples(headers, organism: str = "", limit: int = 50):
    """The samples the person may see, newest first, at most `limit` (1–500, else 422):
    id, hospital, patient, specimen, collected_at, reported_at, organism. `organism` filters."""
    if not 1 <= limit <= 500:
        raise HTTPError(422, "limit is 1 to 500")
    with db.request(headers.get("authorization")) as (conn, _person):
        return conn.execute(
            """select id, hospital, patient, specimen, collected_at, reported_at, organism
               from lab.sample
               where %(organism)s::text = '' or organism = %(organism)s
               order by collected_at desc, id desc
               limit %(limit)s""",
            {"organism": organism, "limit": limit},
        ).fetchall()


@app.get("/api/samples/{sample_id}")
async def sample(headers, sample_id: str):
    """One sample with its patient (the columns the person's group may read), its tests
    (antibiotic, mic, mic_censored, diameter, sir, by antibiotic) and whether it has a report."""
    with db.request(headers.get("authorization")) as (conn, person):
        row = visible(conn, sample_id)
        # The columns are a constant of the person's group (never select * on lab.patient).
        columns = sql.SQL(PATIENT_COLUMNS[person.role])
        patient = conn.execute(
            sql.SQL("select {} from lab.patient p where p.code = %s").format(columns), [row["patient"]]
        ).fetchone()
        tests = conn.execute(
            """select antibiotic, mic, mic_censored, diameter, sir from lab.test
               where sample = %s order by antibiotic""",
            [sample_id],
        ).fetchall()
        report = conn.execute("select exists (select from lab.report where sample = %s)", [sample_id]).fetchone()
        return row | {"patient": patient, "tests": tests, "report": report["exists"]}


@app.post("/api/samples", body=True)
async def register(headers, body):
    """A clinician registers a sample of their hospital: {id, patient, specimen, collected_at,
    received_at}, hospital = the id's three letters. 201 with the row; another hospital's → 403
    (the policy), an existing id → 409, a broken rule or an unknown patient → 422."""
    if not isinstance(body, dict):
        raise HTTPError(422, "a JSON object is needed")
    sample_id = body.get("id")
    values = {
        "id": sample_id,
        "patient": body.get("patient"),
        "hospital": sample_id[:3] if isinstance(sample_id, str) else None,
        "specimen": body.get("specimen"),
        "collected_at": body.get("collected_at"),
        "received_at": body.get("received_at"),
    }
    with db.request(headers.get("authorization")) as (conn, _person):
        row = conn.execute(
            """insert into lab.sample (id, patient, hospital, specimen, collected_at, received_at)
               values (%(id)s, %(patient)s, %(hospital)s, %(specimen)s, %(collected_at)s, %(received_at)s)
               returning *""",
            values,
        ).fetchone()
    return Response(row, status=201)


@app.put("/api/samples/{sample_id}/tests/{antibiotic}", body=True)
async def result(headers, sample_id: str, antibiotic: str, body):
    """A microbiologist records one antibiotic's result: {mic, mic_censored, diameter, sir}
    (insert, or update when the test exists). A clinician → 403; a sample not seen → 404."""
    if not isinstance(body, dict):
        raise HTTPError(422, "a JSON object is needed")
    values = {"sample": sample_id, "antibiotic": antibiotic} | {
        name: body.get(name) for name in ("mic", "mic_censored", "diameter", "sir")
    }
    with db.request(headers.get("authorization")) as (conn, _person):
        visible(conn, sample_id)
        return conn.execute(
            """insert into lab.test (sample, antibiotic, mic, mic_censored, diameter, sir)
               values (%(sample)s, %(antibiotic)s, %(mic)s, %(mic_censored)s, %(diameter)s, %(sir)s)
               on conflict (sample, antibiotic) do update
               set mic = excluded.mic, mic_censored = excluded.mic_censored,
                   diameter = excluded.diameter, sir = excluded.sir
               returning *""",
            values,
        ).fetchone()


@app.get("/api/resistance")
async def resistance(headers, organism: str = "ECO"):
    """Per hospital and antibiotic of `organism`: tested, resistant and rate (resistant / tested,
    3 decimals), the rate null below MIN_N tests; 404 for an organism the network does not report.
    One query for everybody: the policy decides which hospitals it counts."""
    if organism not in ORGANISMS:
        raise HTTPError(404, f"the network does not report {organism}")
    with db.request(headers.get("authorization")) as (conn, _person):
        # A pending test (sir null) is not a tested one. No hospital here: the policy picks them.
        return conn.execute(
            """select s.hospital, t.antibiotic,
                      count(*) as tested,
                      count(*) filter (where t.sir = 'R') as resistant,
                      case when count(*) >= %(min_n)s
                           then round(count(*) filter (where t.sir = 'R')::numeric / count(*), 3)
                      end as rate
               from lab.test t join lab.sample s on s.id = t.sample
               where s.organism = %(organism)s and t.sir is not null
               group by s.hospital, t.antibiotic
               order by s.hospital, t.antibiotic""",
            {"organism": organism, "min_n": MIN_N},
        ).fetchall()


@app.put("/api/samples/{sample_id}/report", body=bytes)
async def put_report(headers, sample_id: str, body):
    """R9 · A microbiologist uploads the sample's PDF report (the body, application/pdf): to
    RustFS under storage.key_of, then its row in lab.report (replaced if there was one).
    Not a PDF → 415; a clinician → 403; a sample not seen → 404. Answers object_key, sha256, bytes."""
    with db.request(headers.get("authorization")) as (conn, person):
        row = visible(conn, sample_id)
        key = storage.key_of(row["hospital"], sample_id)
        # The row first, in the request's transaction: a clinician's 403 comes from the database
        # before anything reaches RustFS. The PDF next; if it fails, the row is rolled back.
        conn.execute(
            """insert into lab.report (sample, object_key, sha256, bytes, uploaded_by)
               values (%s, %s, %s, %s, %s)
               on conflict (sample) do update
               set object_key = excluded.object_key, sha256 = excluded.sha256, bytes = excluded.bytes,
                   uploaded_by = excluded.uploaded_by, uploaded_at = now()""",
            [sample_id, key, hashlib.sha256(body).hexdigest(), len(body), person.login],
        )
        try:
            return storage.put_report(S3, row["hospital"], sample_id, body)
        except ValueError as error:
            raise HTTPError(415, "the report must be a PDF") from error


@app.get("/api/samples/{sample_id}/report")
async def get_report(headers, sample_id: str):
    """R9 · The sample's PDF, read from RustFS by the server (the bucket is never public, and
    RustFS is reachable only through WireGuard) and checked against its SHA-256. 404 without one."""
    with db.request(headers.get("authorization")) as (conn, _person):
        visible(conn, sample_id)
        report = conn.execute("select object_key, sha256 from lab.report where sample = %s", [sample_id]).fetchone()
        if report is None:
            raise HTTPError(404, f"no report for {sample_id}")
        try:
            pdf = storage.get_report(S3, report["object_key"], report["sha256"])
        except ValueError as error:  # not what was stored: never served
            raise HTTPError(502, "the stored report does not match its SHA-256") from error
    return Response(pdf, media_type="application/pdf")
