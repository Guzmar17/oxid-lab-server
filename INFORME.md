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
