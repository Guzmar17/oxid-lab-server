# Informe · ecb-lab-server

Nombre y apellidos: Abraham Cristopher Guzman Martinez

URL pública: `https://ecb-<nom>-<cognom>.francecentral.cloudapp.azure.com/lab/api/me`

Tokens para el profesor (un clínico y un microbiólogo): en el comentario privado de la entrega en
Moodle, **nunca aquí**.

## R1–R6 · La base de datos

Para cada grupo (`clinician`, `microbiologist`) y para `ecb_app` sin `set role`: qué puede leer
y escribir de cada tabla, y qué línea de qué fichero lo dice. Una tabla.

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
