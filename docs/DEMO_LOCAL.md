# Entorno de demostración local — Atletismo Web

Guía para levantar una demostración aislada y repetible con un solo comando de PowerShell, sin tocar datos de producción ni Supabase.

---

## Requisitos

- **Python 3.9+** (en este repositorio se usa el entorno virtual `.venv`, ya creado).
- **PostgreSQL** (la app usa SQLAlchemy + Alembic sobre PostgreSQL). Opciones en orden de preferencia:
  1. Una instalación local de PostgreSQL **con las herramientas de cliente `psql` y `createdb`**.
  2. Docker con el motor en ejecución (el script levanta un contenedor PostgreSQL aislado en `localhost`).
- **Docker Desktop** (solo si se usa la opción 2).

> **Importante:** XAMPP trae MariaDB/MySQL. Esta aplicación **no** usa MySQL ni MariaDB: su motor es PostgreSQL. No intentes apuntar la app a XAMPP.

---

## Un comando de arranque

Desde la raíz del repositorio:

```powershell
.\scripts\iniciar_demo.ps1
```

Qué hace el script, en orden:

1. Verifica que esté en la raíz del repositorio.
2. Comprueba la instalación de Python.
3. Localiza (o crea) el entorno virtual `.venv`, siguiendo la convención del repo.
4. Verifica e instala las dependencias del proyecto solo si faltan (`pip install -r requirements.txt`). No actualiza el gestor de paquetes en cada ejecución.
5. Detecta PostgreSQL usable: instalación local o motor de Docker.
6. Inicializa o reutiliza la base de datos dedicada `atletismo_demo` (sin eliminar ni reiniciar bases existentes).
7. Configura la conexión **sin tocar `.env`** (variables de entorno solo del proceso actual).
8. Genera una `SECRET_KEY` de desarrollo solo en memoria del proceso.
9. Ejecuta `alembic upgrade head` (revisión objetivo del candidato `d7e9f103bc24`).
10. Ejecuta el inicializador idempotente de datos de demostración (`scripts/seed_demo.py`).
11. Levanta la aplicación FastAPI en `http://127.0.0.1:8002`.
12. Imprime las credenciales de demostración y las URL útiles.

> Presiona `Ctrl+C` para detener la aplicación.

---

## Docker (base de datos aislada)

Si no hay PostgreSQL local, el script usa Docker:

- Nombre de contenedor estable: `atletismo-demo-db`.
- Volumen dedicado: `atletismo-demo-pgdata`.
- PostgreSQL vinculado solo a `localhost` (`127.0.0.1:5433`), no expuesto a interfaces externas.
- Reutiliza un contenedor/demo existente si ya está creado (detenido o en ejecución). Nunca elimina contenedores o volúmenes ajenos.
- Nunca destruye automáticamente los datos de la demostración.

**Gestión de credenciales de Docker:** al crear el contenedor, el script genera una contraseña de PostgreSQL y la guarda en el archivo `.demo/db_pass` (carpeta del repositorio, atributos de solo lectura y oculto, ACL restringida al usuario actual). La contraseña se pasa al contenedor mediante `--env-file` (un archivo temporal que se borra tras crear el contenedor), nunca como `-e POSTGRES_PASSWORD=...` en la línea de comandos. En ejecuciones siguientes, reutiliza el contenedor existente y recupera la contraseña de `.demo/db_pass`, por lo que no hace falta adivinarla ni volver a crear la base de datos. Si el contenedor existe pero falta el archivo de credenciales, el script se detiene con un mensaje claro (no adivina ni restablece la base de datos automáticamente).

> Limitación de seguridad: `.demo/db_pass` almacena la contraseña en texto plano con protección a nivel de sistema de archivos (ACL restringida al usuario actual, solo lectura, oculto). Cualquier usuario con acceso de lectura al archivo puede obtenerla. No se imprime en consola.

**Autenticación de PostgreSQL local:** la contraseña se provee a `psql` y a SQLAlchemy mediante la variable de entorno `PGPASSWORD` (ámbito del proceso), nunca como argumento de línea de comandos ni incluida en `DATABASE_URL`. La URL de conexión se construye sin contraseña.

Si el motor de Docker no está en ejecución, el script avisa con el requisito faltante y una recomendación de configuración (ver "Limitaciones").

## PostgreSQL local

Si se detecta una instalación local de PostgreSQL (las herramientas `psql` y `createdb` deben estar disponibles), el script:

1. Intenta conectarse sin contraseña (autenticación de confianza/peer).
2. Si falla, solicita la contraseña de forma segura (`Read-Host -AsSecureString`, no se imprime en consola).
3. Provee la contraseña a `psql` mediante la variable de entorno `PGPASSWORD` (ámbito del proceso), nunca como argumento de línea de comandos.
4. Verifica la conectividad con el servidor.
5. Comprueba si la base `atletismo_demo` ya existe en el catálogo (`pg_database`).
6. La crea solo si no existe (mediante `createdb` o `CREATE DATABASE`), nunca la elimina ni la reinicia automáticamente.
7. Verifica la conexión final a `atletismo_demo`.

XAMPP trae MariaDB/MySQL. Esta aplicación **no** usa MySQL ni MariaDB: su motor es PostgreSQL. No intentes apuntar la app a XAMPP.

---

## Cuentas de demostración

Todas son **local-only**, creadas con el mecanismo real de hash de contraseñas de la aplicación (bcrypt, `app.auth.hash_password`). No se fuerza el cambio de contraseña al entrar (`debe_cambiar_password = false`); se usan las contraseñas reales de demo directamente.

| Rol | Usuario | Contraseña |
|-----|---------|------------|
| Profesor | `demo_profesor` | `DemoProfe2026!` |
| Atleta | `demo_atleta1` | `DemoAtleta2026!` |
| Atleta | `demo_atleta2` | `DemoAtleta2026!` |
| Atleta | `demo_atleta3` | `DemoAtleta2026!` |

Titularidad demo: las cuentas usan el email de dominio dedicado `@atletismo.demo.local` (marcador explícito de titularidad, campo soportado y único), además de los nombres de usuario estables. Nunca se asume titularidad solo por el nombre de usuario.

Las credenciales se imprimen al arrancar. La contraseña de la base de datos y la `SECRET_KEY` nunca se imprimen ni se persisten.

---

## URLs de la aplicación

Con la app en ejecución:

- `http://127.0.0.1:8002/` — raíz (redirige al panel o al login según la sesión).
- `http://127.0.0.1:8002/auth/login` — inicio de sesión.
- `http://127.0.0.1:8002/panel` — panel del profesor (seguimiento diario, incidencias, padrón, finanzas).
- `http://127.0.0.1:8002/inicio` — pantalla del atleta.
- `http://127.0.0.1:8002/parte` — parte diario del atleta (solo atletas).
- `http://127.0.0.1:8002/atletas` — padrón de atletas (solo profesor).
- `http://127.0.0.1:8002/club` — página pública del club.
- `http://127.0.0.1:8002/cuenta` — cambio de contraseña (requiere sesión).

Rutas clave para la demostración:

- **Profesor:** `/panel`, `/atletas`, `/atletas/<id>`, `/estadisticas`, `/pagos`, `/asistencia`.
- **Atleta:** `/inicio`, `/parte`, `/mis-datos`, `/cuenta`.
- **Público:** `/`, `/club`.

---

## Cómo detener y reiniciar

- **Detener:** `Ctrl+C` en la terminal donde corre `.\scripts\iniciar_demo.ps1`.
- **Detener solo PostgreSQL:** `docker stop atletismo-demo-db`. El volumen `atletismo-demo-pgdata` se conserva.
- **Reanudar PostgreSQL:** vuelve a ejecutar `.\scripts\iniciar_demo.ps1`; el script inicia el contenedor dedicado existente.
- **Reiniciar:** ejecuta de nuevo `.\scripts\iniciar_demo.ps1`. Es idempotente: no duplica cuentas, atletas, pagos, asistencias, marcas, partes ni registros diarios. Vuelve a dejar los datos de demostración en el estado conocido.

El script crea o reutiliza `.demo/` en la raíz del repositorio. En modo Docker guarda allí `db_pass` (oculto y con ACL para el usuario actual); `docker_env_*.tmp` solo existe durante la creación del contenedor y se elimina inmediatamente. No crea ni modifica `.env`. También crea `.venv` si no existe y puede instalar `requirements.txt` en ese entorno.

---

## Cómo restablecer los datos de demostración

Si necesitas dejar los datos de demostración en cero y volver a cargarlos:

```powershell
.venv\Scripts\python.exe scripts/seed_demo.py --borrar-demo --confirmar-borrar-demo
```

- Requiere el argumento explícito `--confirmar-borrar-demo`.
- Valida que la base de destino sea `atletismo_demo` en `localhost` antes de borrar.
- Borra **solo** registros con titularidad demostración (dominio de email `@atletismo.demo.local`). Nunca toca registros ajenos ni elimina la base de datos.
- No se ejecuta automáticamente durante el arranque.

Si no se puede garantizar un restablecimiento seguro, no se implementa; en ese caso, volver a ejecutar `.\scripts\iniciar_demo.ps1` restaura los datos demo al estado conocido (idempotente).

---

## Aislamiento de la base de datos

- Base de datos dedicada: `atletismo_demo`.
- URL de conexión dedicada, inyectada solo como variable de entorno del proceso (`DATABASE_URL`), nunca escrita en `.env` ni en `.env.example`.
- La app lee `DATABASE_URL` del entorno (sobrescribe cualquier valor de `.env` si existiera), así que el `.env` del usuario queda intacto.
- La URL exige PostgreSQL, host `localhost` o `127.0.0.1`, base `atletismo_demo` y puerto válido. Se rechazan parámetros en la URL y las anulaciones `PGHOSTADDR` y `PGSERVICE`. Sobre la conexión efectiva se comprueban el nombre, el motor y la marca de aprovisionamiento descartable.
- El iniciador asigna la marca al crear una base local nueva o un contenedor con un volumen nuevo. Si una base demo anterior carece de la marca, el proceso se detiene antes de migrar o sembrar. Conservá ese entorno y provisioná una instancia demo nueva con almacenamiento independiente.
- Los registros de demostración se identifican por el dominio de email dedicado `@atletismo.demo.local` más los nombres de usuario estables. El inicializador solo crea/actualiza/borra esos registros; los registros ajenos se preservan.
- Nunca se conecta a Supabase ni a producción. Nunca se reutiliza una base de datos no identificada.
- Ninguna contraseña de base de datos, URL completa de conexión ni `SECRET_KEY` se imprime en consola ni se persiste en `.env`.

---

## Datos de la demostración

Cubre las pantallas del profesor y del atleta:

- Padrón de atletas y ficha del atleta (profesor).
- Partes diarios McLean (`mclean_1_5`) recientes:
  1. `demo_atleta1`: parte completo de hoy, entrenó y reportó **molestia** (rodillas, dolor 6/10), además de registro previo con sesiones históricas conservadas.
  2. `demo_atleta2`: parte previo con entrenamiento y **descanso hoy (`0 UA`)** (`entreno_hoy = false`).
  3. `demo_atleta3`: **sin parte hoy** (falta de reporte); reportó **síntomas** (fiebre y tos) ayer.
- Asistencia, marcas, pagos y estado de cuenta (`demo_atleta2` debe el mes en curso, para mostrar deuda).

---

## Errores comunes y resolución

| Error | Causa probable | Resolución |
|-------|----------------|------------|
| No se encontró Python | Python no está en el PATH | Instala Python 3.9+ y reinicia la terminal |
| No se puede crear el entorno virtual | Falta permiso o `venv` | Ejecuta desde una terminal con permisos sobre la carpeta del repo |
| No se encontró PostgreSQL ni Docker | Falta el motor de base de datos | Instala PostgreSQL localmente o inicia Docker Desktop y vuelve a ejecutar |
| Docker: el motor no responde | Docker Desktop aún no terminó de iniciarse | Espera a que el ícono de Docker Desktop se estabilice y ejecuta de nuevo |
| `alembic upgrade head` falla | `DATABASE_URL` no apunta a `atletismo_demo` en localhost | El script valida esto; si falla, revisa que no haya un `.env` con otra base y ejecuta de nuevo |
| No se puede entrar con las cuentas demo | La base no tiene los datos demo | Ejecuta `.\scripts\iniciar_demo.ps1` de nuevo (idempotente) |

---

## Limitaciones

- Se requiere una instalación local de PostgreSQL (con `psql`/`createdb`) o Docker Desktop con el motor en ejecución para correr el demo completo. El script verifica estos requisitos y se detiene con un mensaje claro si faltan, sin escribir en ninguna base de datos.
- La app escucha en `127.0.0.1:8002` (solo loopback) para no exponerla en la red local.
- Las cuentas de demostración no fuerzan cambio de contraseña (`debe_cambiar_password = false`) porque ya traen contraseñas reales de demo; esto es una simplificación del entorno demo y no se debe replicar en producción.
- No se implementó un restablecimiento destructivo automático; el restablecimiento es explícito (`--borrar-demo --confirmar-borrar-demo`) y afecta solo registros demo.
- La verificación contra PostgreSQL real (conexión, identidad de la base, `alembic upgrade head` sobre `atletismo_demo`, creación de cuentas y datos demo, idempotencia ejecutada) depende de que PostgreSQL o Docker estén disponibles en la máquina del propietario.

---

## Verificación de pruebas automatizadas

La suite de pruebas del repositorio corre sobre SQLite en memoria y no toca PostgreSQL:

```powershell
.venv\Scripts\python.exe -m pytest
```

Incluye pruebas del entorno de demostración (`tests/test_demo_environment.py`) para identidad de base, titularidad, secretos, argumentos y el comportamiento real del helper PowerShell de verificación. La prueba ejecuta PowerShell cuando está disponible y cubre salida nula, vacía, espacios, nombre inesperado y código de salida no cero.

---

## Estado de validación local (12 de noviembre de 2026)

| Área de validación | Estado | Detalle |
|--------------------|--------|---------|
| Área | Resultado observado |
|------|---------------------|
| Docker Desktop / daemon | Disponible; contenedor dedicado `atletismo-demo-db`, PostgreSQL 15, puerto loopback 5433 y volumen `atletismo-demo-pgdata`. |
| PostgreSQL real | Conexión verificada; `current_database()` devolvió exactamente `atletismo_demo` y el motor informó PostgreSQL. |
| Alembic | `alembic upgrade head` completó; revisión `c4b8e2d91f07` (vigente en aquella prueba histórica; la revisión objetivo actual es `d7e9f103bc24`). |
| Seed | Completado dos veces. Conteos estables: 4 usuarios, 3 partes diarios, 12 semanales, 3 marcas, 15 asistencias y 2 pagos. |
| Aplicación / HTTP | Uvicorn inició en `http://127.0.0.1:8002`; `/auth/login`, `/` y `/club` respondieron HTTP 200. |
| Navegador | Inicio de sesión del profesor demo completado; panel autenticado visible en `/panel`. |
| Pruebas | `python -m pytest -q`: 465 passed, 5 skipped; una advertencia de deprecación de Starlette/httpx. |

La conexión PostgreSQL, migración, seed repetido, HTTP, navegador, parser de PowerShell y `py_compile` se ejecutaron realmente en esta máquina. Las pruebas automatizadas usan SQLite/mocks donde corresponde; no sustituyen la validación PostgreSQL real anterior.

