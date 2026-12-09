param(
    [string]$Python = ".\.venv\Scripts\python.exe",
    [string[]]$Archivos = @(
        'tests/test_indicadores_diarios.py',
        'tests/test_evolucion_atleta.py',
        'tests/test_panel_versiones_pg.py',
        'tests/test_panel_administrativo.py',
        'tests/test_parte_diaria_concurrency_pg.py',
        'tests/test_integridad_permisos.py',
        'tests/test_vistas_complementarias.py',
        'tests/test_retirada_semanal.py'
    ),
    [string]$Filtro = 'not migrado'
)

if (-not $Archivos -or $Archivos.Count -eq 0) {
    throw 'Debes indicar al menos un archivo en -Archivos.'
}

$ErrorActionPreference = 'Stop'
$pythonPath = (Get-Command $Python -ErrorAction Stop).Source
Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    # Nunca se inicia un contenedor en un host remoto.
    if ((docker context show) -ne 'desktop-linux' -or
        (docker context inspect desktop-linux --format '{{.Endpoints.docker.Host}}') -ne 'npipe:////./pipe/dockerDesktopLinuxEngine' -or
        !(docker info --format '{{.ServerVersion}}')) {
        throw 'Se requiere Docker Desktop local con el motor Linux iniciado.'
    }
    if ($env:DOCKER_HOST -or $env:DOCKER_CONTEXT) { throw 'Quita las anulaciones de contexto Docker para esta verificación.' }
    $sufijo = [guid]::NewGuid().ToString('N').Substring(0, 12)
    $instancia = "p2-2-1-imp03-$sufijo"
    $base = "atle_test_p2_2_1_$sufijo"
    $propietario = "atle_owner_$sufijo"
    $usuario = "atle_p2_2_1_$sufijo"
    $clave = [guid]::NewGuid().ToString('N')
    $previas = @{}
    foreach ($variable in 'POSTGRES_PASSWORD', 'PARTE_DIARIA_TEST_DATABASE_URL', 'PARTE_DIARIA_PG_DISPOSABLE_VERIFIED') {
        $previas[$variable] = [Environment]::GetEnvironmentVariable($variable)
    }
    $listener = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback, 0)
    $listener.Start()
    $puerto = $listener.LocalEndpoint.Port
    $listener.Stop()
    $cid = $null
    try {
        $env:POSTGRES_PASSWORD = [guid]::NewGuid().ToString('N')
        $cid = docker run --pull never --rm -d --name "atletismo-imp03-$sufijo" --tmpfs /var/lib/postgresql/data `
            --publish "127.0.0.1:${puerto}:5432" --label atletismo.task=phase2.2.1 `
            --label atletismo.purpose=postgres-concurrency-validation --label atletismo.disposable=true `
            --label "atletismo.instance-id=$instancia" --label "atletismo.database=$base" `
            --label "atletismo.database-user=$usuario" --label "atletismo.database-owner=$propietario" `
            --env "POSTGRES_USER=$propietario" --env "POSTGRES_DB=$base" --env POSTGRES_PASSWORD postgres:16
        if ($LASTEXITCODE -ne 0 -or $cid -notmatch '^[a-f0-9]{64}$') { throw 'No se creó el contenedor de pruebas.' }
        $listo = $false
        for ($i = 0; $i -lt 25; $i++) {
            docker exec $cid pg_isready -h 127.0.0.1 -U $propietario -d $base -q
            if ($LASTEXITCODE -eq 0) { $listo = $true; break }
            Start-Sleep -Milliseconds 750
        }
        if (!$listo) { throw 'PostgreSQL no inició.' }
@"
CREATE ROLE $usuario LOGIN PASSWORD '$clave' NOSUPERUSER NOCREATEDB NOCREATEROLE;
GRANT CREATE ON DATABASE $base TO $usuario;
GRANT CREATE, USAGE ON SCHEMA public TO $usuario;
COMMENT ON DATABASE $base IS 'atletismo-validation:$instancia';
"@ | docker exec -i $cid psql -X -q -v ON_ERROR_STOP=1 -U $propietario -d $base
        if ($LASTEXITCODE -ne 0) { throw 'Falló la preparación de PostgreSQL.' }
        $env:PARTE_DIARIA_TEST_DATABASE_URL = "postgresql://${usuario}:${clave}@127.0.0.1:${puerto}/$base"
        $env:PARTE_DIARIA_PG_DISPOSABLE_VERIFIED = "cid=$cid;db=$base;user=$usuario"
        if ($Filtro) {
            & $pythonPath -m pytest -q -ra -m pg @Archivos -k $Filtro
        } else {
            & $pythonPath -m pytest -q -ra -m pg @Archivos
        }
        $resultado = $LASTEXITCODE
    } finally {
        if ($cid -match '^[a-f0-9]{64}$') { docker stop --time 3 $cid | Out-Null }
        foreach ($variable in $previas.Keys) {
            [Environment]::SetEnvironmentVariable($variable, $previas[$variable])
        }
    }
} finally {
    Pop-Location
}
exit $resultado
