# Informe · ecb-lab-server

Nombre y apellidos: Abraham Cristopher Guzman Martinez

URL pública: `https://ecb-<nom>-<cognom>.francecentral.cloudapp.azure.com/lab/api/me`

Tokens para el profesor (un clínico y un microbiólogo): en el comentario privado de la entrega en
Moodle, **nunca aquí**.

## R1–R6 · La base de datos

Para cada grupo (`clinician`, `microbiologist`) y para `ecb_app` sin `set role`: qué puede leer
y escribir de cada tabla, y qué línea de qué fichero lo dice. Una tabla.

**R4, R5 · Quién puede qué.** Las líneas son de [db/3_privileges.sql](db/3_privileges.sql) salvo
que se indique otro fichero. Las filas que ve cada grupo dentro de estas tablas las decide R6.

| Tabla | `clinician` | `microbiologist` | `ecb_app` sin `set role` | `ecb_backup` |
|---|---|---|---|---|
| `lab.hospital` | leer (20) | leer (25) | nada | leer (31) |
| `lab.patient` | leer todas las columnas (36) | leer solo `code`, `birth_date`, `sex` (37) | nada | leer (31) |
| `lab.sample` | leer (20), registrar (21) | leer (25) | nada | leer (31) |
| `lab.test` | leer (20) | leer (25), escribir: `insert`, `update` (26) | nada | leer (31) |
| `lab.report` | leer (20) | leer (25), escribir: `insert`, `update` (26) | nada | leer (31) |
| `lab.staff` | nada (28) | nada (28) | solo vía `lab.whoami(token)`: `login, role, hospital` de su token ([db/4_policies.sql:11-19](db/4_policies.sql#L11-L19)) | leer (31) |

- **PUBLIC no tiene nada:** ni conexión a la base de datos ([lab/setup.py:28](lab/setup.py#L28)), ni el
  esquema ni las tablas (11-12), ni `lab.whoami` ([db/4_policies.sql:17](db/4_policies.sql#L17)).
- **`ecb_app` sin `set role` no lee ninguna tabla:** es `noinherit` ([db/1_roles.sql:19](db/1_roles.sql#L19)).
  Lo único suyo es `usage` sobre el esquema y `execute` sobre `lab.whoami`
  ([db/4_policies.sql:18-19](db/4_policies.sql#L18-L19)).
- **`ecb_backup` lee y no escribe:** solo tiene `select` (31) y `bypassrls`, para copiar todas las filas
  ([db/1_roles.sql:23](db/1_roles.sql#L23)).
- **Ningún grupo borra nada, y nadie tiene `grant all`.**
- **R5 · columnas:** el microbiólogo no lee el nombre ni el código postal del paciente. Es un privilegio
  de columna (37), no una vista, así que `select *` o `select given_name from lab.patient` lo rechaza
  la propia base de datos con 403. Por eso el servidor pide las columnas con `PATIENT_COLUMNS[rol]`.

**R6 · Qué filas** ([db/4_policies.sql](db/4_policies.sql)). La persona es
`current_setting('lab.login', true)`, que el servidor fija en cada petición después de comprobar el
token. Su hospital y su rol los dan `lab.my_hospital()` y `lab.my_role()`. Son funciones
`security definer` de `lab_owner`, porque ningún grupo puede leer `lab.staff`.

- **Clínico:** ve y registra solo muestras de su hospital (`hospital = lab.my_hospital()`, en
  `using` para leer y en `with check` para insertar). De `test`, `patient` y `report` solo ve las
  filas de esas muestras.
- **Microbiólogo:** ve toda la red, pero solo si su login es de verdad de un microbiólogo
  (`lab.my_role() = 'microbiologist'`).
- **Sin `lab.login`, ninguna fila:** las dos funciones devuelven null, y null no deja pasar ninguna
  política. Lo mismo pasa con un login de microbiólogo usado como `clinician` (no tiene hospital), y
  con uno de clínico usado como `microbiologist` (su rol no coincide).
- **RLS activada y forzada (`force`)** en `sample`, `test`, `patient` y `report`: ni siquiera su
  propietario, `lab_owner`, puede leer saltándose las políticas. Solo pueden el superusuario y
  `ecb_backup`, que tiene `bypassrls`.
- **El servidor no filtra por hospital en ningún sitio:** hace la misma consulta para todos, y la
  política decide qué filas salen.

La salida de `\dp lab.*` y de `select * from pg_policies where schemaname = 'lab'`, como
`ecb_app` en Isard.

Por qué `ecb_app` es `noinherit`, y qué pasaría si no lo fuera.

**R1 · `noinherit`.** `ecb_app` es miembro de `clinician` y de `microbiologist`
([db/1_roles.sql](db/1_roles.sql)), pero con `noinherit` no hereda ningún privilegio de los dos
grupos: conectado y sin `set role`, no puede leer ni escribir ninguna tabla de `lab`. Solo tiene
los derechos de un grupo después de `set local role clinician` (o `microbiologist`), que el
servidor ejecuta en cada petición según quién la envía, y que termina con la transacción. Así
cada consulta se ejecuta con los privilegios y las políticas de un solo grupo, y lo mínimo que
puede hacer `ecb_app` por sí solo es nada.

Si fuera `inherit`, `ecb_app` tendría siempre la unión de los privilegios de los dos grupos sin
hacer `set role`: una petición que olvidara el `set local role`, o alguien que consiguiera enviar
SQL por la conexión del servidor, podría leer y escribir todo lo que puede cualquiera de los dos
grupos (un clínico haría cosas de microbiólogo y al revés). Además, las políticas escritas para
`clinician` o `microbiologist` se aplicarían todas a la vez, porque `ecb_app` sería miembro
efectivo de ambos: la política del microbiólogo (toda la red) dejaría ver a un clínico los
pacientes de los otros hospitales, y la separación entre grupos dependería solo de que el código
no se equivocara nunca.

## R7 · La sesión

Qué hace que lo que fija una petición (`lab.login`, el rol) no llegue a la siguiente. Si alguien
pudiera enviar SQL por la conexión de `ecb_app`, qué podría hacer y qué no.

**Qué no llega a la petición siguiente.** Para cada petición, [lab/db.py](lab/db.py) abre una
transacción y dentro de ella hace tres cosas: comprueba el token con `lab.whoami`, fija el login con
`set_config('lab.login', login, true)` y cambia de rol con `set local role <grupo>`. El `true` y el
`local` hacen lo mismo: el valor solo dura hasta el final de la transacción. Al hacer `commit` (o
`rollback` si hay un error), la conexión vuelve a ser `ecb_app` con `lab.login` vacío, es decir,
nadie. El test `test_it_ends_with_the_transaction` lo comprueba sobre la misma conexión. Con un
`set role` sin `local` o un `set_config(…, false)`, el rol y el login se quedarían en la conexión,
y la siguiente petición, de otra persona, empezaría con los permisos y las filas de la anterior.
Además:

- **El nombre del rol** viene de `lab.staff`. Solo entra en `set role` si está en `db.ROLES`, y entra
  con `sql.Identifier`, porque un identificador no puede ir como parámetro `%s`.
- **Los valores** (el token, el login) van siempre como parámetros, nunca pegados en el SQL.
- **Cada error de la base de datos** se traduce a un código HTTP con `db.refusal`:
  - falta un privilegio o una política rechaza la fila → **403**;
  - la fila ya existe (duplicado) → **409**;
  - se rompe una regla (`check`, referencia, `not null` o un valor mal formado) → **422**;
  - cualquier otro error es un fallo del servidor y se lanza tal cual.

**Qué podría hacer una inyección de SQL.** Quien consiguiera enviar SQL por la conexión de
`ecb_app` actuaría como `ecb_app`.

- **Podría:**
  - cambiar a cualquiera de los dos grupos con `set role`, porque `ecb_app` es miembro de los dos;
  - hacerse pasar por cualquier login con `set_config('lab.login', …)`, porque las políticas se fían
    de ese valor.

  Con eso podría leer las filas de toda la red, incluidos los nombres de los pacientes de cualquier
  hospital (como un clínico de ese hospital). También podría hacer las escrituras que tienen los
  grupos: registrar muestras y escribir resultados e informes.
- **No podría:**
  - borrar nada, ni cambiar el hospital de una muestra: ningún grupo tiene `delete`, ni `update` sobre
    `sample`;
  - leer `lab.staff` ni los hashes de los tokens: ningún grupo tiene permiso sobre esa tabla, y
    `lab.whoami` solo devuelve la fila del token que se le pasa;
  - crear, cambiar o borrar tablas, funciones o políticas: no tiene `create` en el esquema ni es
    propietario de nada;
  - convertirse en `lab_owner`, `ecb_backup` o `postgres`, porque no es miembro de esos roles; ni
    saltarse una regla `check` o una clave.

Por eso las consultas del servidor van siempre con parámetros. Los permisos y las políticas
protegen de un fallo del código del servidor que se equivoque de persona, no de una inyección. Lo
que sí garantizan es que, incluso con una inyección, el daño se limita a lo que pueden hacer los
dos grupos.

## R8, R9 · El servidor y los informes

Las órdenes `curl` y las respuestas: Laia ve una muestra de Riubaix y no una de l'Olivar (404);
Laia intenta registrar una muestra de l'Olivar (403); Jordi sube un informe y Laia lo lee.

## R10 · La copia

La salida de una copia del temporizador y de una restauración (`python -m lab.backup restore`),
con los recuentos. Qué pasa si la copia se hace con un rol sin `bypassrls`, y por qué es mejor
así.

## R11 · Isard

`isard list` con las cuatro máquinas, `rc admin info cluster cluster` con `Disks: 3 (3 online)`
y `EC Parity`, y `table pg_hba_file_rules`. Apaga `rustfs-3` con `isard stop`, sube un informe y
léelo: las órdenes y las respuestas.

## R12 · Azure

`sudo wg show isard` en Azure, `systemctl list-timers ecb-backup.timer`, y por qué el `DNS` de
la configuración de Isard no puede estar.

## Autoevaluación

| # | Puntos que me doy | Evidencia |
|---:|---:|---|
| R1 | / 6 | |
| R2 | / 10 | |
| R3 | / 7 | |
| R4 | / 9 | |
| R5 | / 5 | |
| R6 | / 13 | |
| R7 | / 9 | |
| R8 | / 11 | |
| R9 | / 7 | |
| R10 | / 8 | |
| R11 | / 9 | |
| R12 | / 6 | |
