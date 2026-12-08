"""R7 · One request, one transaction, one person.

The server logs in as ecb_app, which can do nothing by itself (noinherit). For each request:
the token says who it is (lab.whoami), `set_config('lab.login', …, true)` tells the policies,
and `set local role` gives the person's group its privileges. Both end with the transaction,
so nothing of one request is left on the connection for the next.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass

import psycopg
from oxid_server import HTTPError
from psycopg import errors, sql
from psycopg.rows import dict_row
from psycopg.types.numeric import FloatLoader
from psycopg.types.string import TextLoader

from . import config

#: The groups a request may become. A role read from the database is checked against this list
#: before it goes into `set role`: an identifier cannot be a parameter.
ROLES = ("clinician", "microbiologist")

#: A 401's header (pairs, as the server sends them): which kind of credentials to come back with.
BEARER = [("www-authenticate", "Bearer")]


@dataclass(frozen=True)
class Person:
    login: str
    role: str
    hospital: str | None


def connect() -> psycopg.Connection:
    """ecb_app's connection (ECB_DATABASE_URL), rows as dicts. JSON has no date and no decimal:
    a timestamp arrives as its text (`2026-01-05 12:50:00`) and a numeric as a float. Given."""
    conn = psycopg.connect(config.need("ECB_DATABASE_URL"), row_factory=dict_row)
    for name in ("timestamp", "timestamptz", "date"):
        conn.adapters.register_loader(name, TextLoader)
    conn.adapters.register_loader("numeric", FloatLoader)
    return conn


def token_of(authorization: str | None) -> str:
    """The token of an `Authorization: Bearer <token>` header; 401 without one."""
    scheme, _, token = (authorization or "").strip().partition(" ")
    token = token.strip()
    if scheme.lower() != "bearer" or not token or " " in token:
        raise HTTPError(401, "a token is needed: Authorization: Bearer <token>", BEARER)
    return token


def refusal(error: psycopg.Error) -> HTTPError:
    """What a database error means to the client: a privilege or a policy → 403, a duplicate →
    409, a broken rule (check, reference, not null, a malformed value) → 422. Anything else is
    the server's fault and is raised as it is."""
    why = error.diag.message_primary
    if isinstance(error, errors.InsufficientPrivilege):  # a grant missing, or a row a policy refuses
        return HTTPError(403, f"not allowed: {why}")
    if isinstance(error, errors.UniqueViolation):
        return HTTPError(409, f"it exists already: {why}")
    broken_rule = (errors.CheckViolation, errors.ForeignKeyViolation, errors.NotNullViolation, psycopg.DataError)
    if isinstance(error, broken_rule):
        return HTTPError(422, f"a rule of the data is broken: {why}")
    raise error


@contextmanager
def request(authorization: str | None) -> Iterator[tuple[psycopg.Connection, Person]]:
    """The connection, in a transaction where the database knows the person; 401 for an unknown
    token. Commits when the block ends, rolls back when it raises; a database error becomes
    refusal()'s HTTPError."""
    token = token_of(authorization)
    conn = connect()
    try:
        # The transaction starts here (psycopg opens one at the first statement): whoami, the
        # login and the role are all in it, and all of it ends at the commit or the rollback.
        row = conn.execute("select login, role, hospital from lab.whoami(%s)", [token]).fetchone()
        if row is None:
            raise HTTPError(401, "unknown token", BEARER)
        if row["role"] not in ROLES:  # an identifier goes into `set role` only from this list
            raise RuntimeError(f"lab.staff gives {row['login']} an unknown role")
        # true: local to the transaction. `local`: the same. Neither reaches the next request.
        conn.execute("select set_config('lab.login', %s, true)", [row["login"]])
        conn.execute(sql.SQL("set local role {}").format(sql.Identifier(row["role"])))
        yield conn, Person(**row)
        conn.commit()
    except psycopg.Error as error:
        conn.rollback()
        raise refusal(error) from error
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()
