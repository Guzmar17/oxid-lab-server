-- R6 · Which rows. A clinician sees and writes only their hospital; a microbiologist, all of
-- the network. The person is the request's: `lab.login`, set by the server with
-- set_config(…, true) inside the request's transaction (lab/db.py), after it checked the token.
--
-- Run as the superuser in `ecb`, after 3_privileges.sql. The functions belong to lab_owner.

set role lab_owner;

-- Given: the request's person from their token, for ecb_app only (security definer: ecb_app
-- cannot read lab.staff, the function's owner can).
create function lab.whoami(token text) returns table (login text, role text, hospital text)
language sql stable security definer set search_path = pg_catalog, lab
as $$
    select login, role, hospital from lab.staff
    where token_hash = encode(sha256(convert_to(token, 'UTF8')), 'hex')
$$;
revoke execute on function lab.whoami(text) from public;
grant usage on schema lab to ecb_app;  -- to reach the function: no table of it
grant execute on function lab.whoami(text) to ecb_app;

-- The request's person, from `lab.login`: their hospital and their role. Security definer, because
-- no group may read lab.staff (3_privileges.sql); the functions read one row of it and answer one
-- value. No `lab.login` (or a login that is nobody) → null, and null lets no row through a policy.
-- A microbiologist has no hospital: null too, so a microbiologist's login set as a clinician sees nothing.
create function lab.my_hospital() returns text
language sql stable security definer set search_path = pg_catalog, lab
as $$
    select hospital from lab.staff where login = current_setting('lab.login', true)
$$;

create function lab.my_role() returns text
language sql stable security definer set search_path = pg_catalog, lab
as $$
    select role from lab.staff where login = current_setting('lab.login', true)
$$;

revoke execute on function lab.my_hospital(), lab.my_role() from public;
grant execute on function lab.my_hospital(), lab.my_role() to clinician, microbiologist;

-- Row level security on the four tables that hold patients' data, forced: also for their owner,
-- lab_owner, so not even the tables' owner reads around a policy (only a superuser and ecb_backup,
-- bypassrls, do). lab.hospital and lab.staff hold no patient's data: privileges are enough there.
alter table lab.sample enable row level security;
alter table lab.sample force row level security;
alter table lab.test enable row level security;
alter table lab.test force row level security;
alter table lab.patient enable row level security;
alter table lab.patient force row level security;
alter table lab.report enable row level security;
alter table lab.report force row level security;

-- A clinician: the samples of their hospital, to read and to register (with check: an insert of
-- another hospital's sample is refused). No update or delete policy: no privilege either.
create policy clinician_reads on lab.sample for select to clinician
    using (hospital = lab.my_hospital());
create policy clinician_registers on lab.sample for insert to clinician
    with check (hospital = lab.my_hospital());

-- …and only the tests, the patients and the reports of those samples.
create policy clinician_reads on lab.test for select to clinician
    using (exists (select from lab.sample s where s.id = test.sample and s.hospital = lab.my_hospital()));
create policy clinician_reads on lab.patient for select to clinician
    using (exists (select from lab.sample s where s.patient = patient.code and s.hospital = lab.my_hospital()));
create policy clinician_reads on lab.report for select to clinician
    using (exists (select from lab.sample s where s.id = report.sample and s.hospital = lab.my_hospital()));

-- A microbiologist: the whole network, if the login really is a microbiologist's. What they may
-- do with the rows (read; write tests and reports) is the privileges' business, not the policy's.
create policy microbiologist_network on lab.sample for all to microbiologist
    using (lab.my_role() = 'microbiologist');
create policy microbiologist_network on lab.test for all to microbiologist
    using (lab.my_role() = 'microbiologist');
create policy microbiologist_network on lab.patient for all to microbiologist
    using (lab.my_role() = 'microbiologist');
create policy microbiologist_network on lab.report for all to microbiologist
    using (lab.my_role() = 'microbiologist');

reset role;
