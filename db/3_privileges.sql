-- R4, R5 · Who may do what, table by table and column by column.
-- Run as the superuser in `ecb`, after 2_schema.sql (lab.setup has already revoked the
-- database from PUBLIC and granted `connect` to ecb_app and ecb_backup).
--
-- Start from nothing: PUBLIC is every role, also the ones created tomorrow.

set role lab_owner;

-- R4 · PUBLIC: nothing. A new schema and new tables give PUBLIC nothing already; said here anyway,
-- so the file holds the whole answer and a later default cannot slip in.
revoke all on schema lab from public;
revoke all on all tables in schema lab from public;

-- To reach a table, a group must first reach its schema. ecb_app gets its `usage` in
-- 4_policies.sql (for lab.whoami) and nothing else: alone, it reads no table.
grant usage on schema lab to clinician, microbiologist, ecb_backup;

-- A clinician registers samples of their hospital (the policy, R6, says which rows) and reads
-- the results and the reports. Never updates or deletes a sample, never writes a result.
grant select on lab.hospital, lab.sample, lab.test, lab.report to clinician;
grant insert on lab.sample to clinician;

-- A microbiologist writes results (PUT: insert, or update when the test exists) and reports
-- (replaced when there was one), and reads samples, but never registers or changes one.
grant select on lab.hospital, lab.sample, lab.test, lab.report to microbiologist;
grant insert, update on lab.test, lab.report to microbiologist;

-- lab.staff (logins and token hashes) is read by no group: only lab.whoami, as its owner.

-- The backup reads every table, every row (bypassrls, 1_roles.sql) and writes none.
grant select on all tables in schema lab to ecb_backup;

-- R5 · Columns. A clinician reads the whole patient; a microbiologist, only what epidemiology
-- needs: code, birth date and sex. Not the name, not the postcode. A column privilege, not a
-- view: `select *` or `select given_name` from lab.patient is refused by the database itself.
grant select on lab.patient to clinician;
grant select (code, birth_date, sex) on lab.patient to microbiologist;

reset role;
