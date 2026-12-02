# RevenuePulse PowerShell Development Launcher
param(
    [ValidateSet("all", "backend", "frontend", "etl", "test")]
    [string]$Mode = "all",
    [string]$BackendHost = "127.0.0.1",
    [int]$ApiPort = 8000,
    [int]$UiPort = 8501,
    [int]$StartupTimeoutSeconds = 30,
    [switch]$Headless
)

$ErrorActionPreference = "Stop"
$RootDir = $PSScriptRoot
$Py = Join-Path $RootDir ".venv\Scripts\python.exe"
$EnvFile = Join-Path $RootDir ".env"

if (-not (Test-Path $Py)) {
    throw "Virtual environment not found at '$Py'. Create it with: py -3.12 -m venv .venv"
}

function Assert-PortFree {
    param([int]$Port, [string]$ServiceName)
    $listeners = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
    if ($listeners) {
        $owningPid = ($listeners | Select-Object -First 1).OwningProcess
        $procName = (Get-Process -Id $owningPid -ErrorAction SilentlyContinue).ProcessName
        throw "Port $Port required by $ServiceName is already in use by PID $owningPid ($procName). Stop it first (Stop-Process -Id $owningPid) or pass a different port."
    }
}

function Assert-DatabaseReady {
    if (-not (Test-Path $EnvFile)) {
        throw "Missing .env file at '$EnvFile'. Copy .env.example to .env and configure PostgreSQL credentials first."
    }
    $dbCheck = & $Py -c "from backend.app.database.connection import check_database_health; ok, msg = check_database_health(); print(msg); raise SystemExit(0 if ok else 1)" 2>&1
    if ($LASTEXITCODE -ne 0) {
        throw "Database pre-flight check failed: $dbCheck"
    }
    Write-Host "Database pre-flight OK: $dbCheck"
}

function Wait-BackendHealthy {
    param(
        [System.Diagnostics.Process]$Process,
        [string]$HealthUrl,
        [int]$TimeoutSeconds
    )
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    while ((Get-Date) -lt $deadline) {
        if ($Process.HasExited) {
            throw "FastAPI backend exited unexpectedly during startup with exit code $($Process.ExitCode)."
        }
        $client = New-Object System.Net.Sockets.TcpClient
        try {
            $async = $client.BeginConnect($BackendHost, $ApiPort, $null, $null)
            if ($async.AsyncWaitHandle.WaitOne(250, $false)) {
                $client.EndConnect($async)
                $client.Close()
                $healthOut = & $Py -c "import httpx, sys; r = httpx.get(sys.argv[1], timeout=3.0, trust_env=False); print(r.status_code); sys.exit(0 if r.status_code == 200 else 1)" $HealthUrl 2>&1
                if ($LASTEXITCODE -eq 0) {
                    Write-Host "FastAPI backend is healthy at $HealthUrl"
                    return
                }
            }
        } catch {
            # Port not accepting connections yet; continue polling until timeout.
        } finally {
            $client.Dispose()
        }
        Start-Sleep -Milliseconds 300
    }
    throw "Timed out waiting ${TimeoutSeconds}s for FastAPI backend health check at $HealthUrl"
}

Push-Location $RootDir
try {
    $env:PYTHONUTF8 = "1"
    $streamlitArgs = @("-m", "streamlit", "run", "frontend/app.py", "--server.port", "$UiPort")
    if ($Headless) {
        $streamlitArgs += @("--server.headless", "true")
    }

    switch ($Mode) {
        "etl" {
            Assert-DatabaseReady
            & $Py -m backend.app.etl.pipeline
            exit $LASTEXITCODE
        }
        "test" {
            & $Py -m pytest -v backend/tests
            exit $LASTEXITCODE
        }
        "backend" {
            Assert-DatabaseReady
            Assert-PortFree -Port $ApiPort -ServiceName "FastAPI backend"
            Write-Host "Starting FastAPI backend on http://${BackendHost}:${ApiPort} ..."
            & $Py -m uvicorn backend.app.main:app --host $BackendHost --port "$ApiPort"
            exit $LASTEXITCODE
        }
        "frontend" {
            $env:BACKEND_URL = "http://${BackendHost}:${ApiPort}"
            Assert-PortFree -Port $UiPort -ServiceName "Streamlit frontend"
            Write-Host "Starting Streamlit frontend on http://127.0.0.1:${UiPort} (BACKEND_URL=$($env:BACKEND_URL)) ..."
            & $Py @streamlitArgs
            exit $LASTEXITCODE
        }
        "all" {
            Assert-DatabaseReady
            Assert-PortFree -Port $ApiPort -ServiceName "FastAPI backend"
            Assert-PortFree -Port $UiPort -ServiceName "Streamlit frontend"

            $backendUrl = "http://${BackendHost}:${ApiPort}"
            $healthUrl = "$backendUrl/api/health"
            $env:BACKEND_URL = $backendUrl

            Write-Host "Starting FastAPI backend on $backendUrl ..."
            $backendProc = Start-Process -FilePath $Py `
                -ArgumentList @("-m", "uvicorn", "backend.app.main:app", "--host", $BackendHost, "--port", "$ApiPort") `
                -WorkingDirectory $RootDir `
                -NoNewWindow `
                -PassThru

            try {
                Wait-BackendHealthy -Process $backendProc -HealthUrl $healthUrl -TimeoutSeconds $StartupTimeoutSeconds
                Write-Host "Starting Streamlit frontend on http://127.0.0.1:${UiPort} ..."
                & $Py @streamlitArgs
                exit $LASTEXITCODE
            } finally {
                if ($backendProc -and -not $backendProc.HasExited) {
                    Write-Host "Stopping FastAPI backend (PID $($backendProc.Id)) ..."
                    Stop-Process -Id $backendProc.Id -Force -ErrorAction SilentlyContinue
                }
            }
        }
    }
} finally {
    Pop-Location
}
