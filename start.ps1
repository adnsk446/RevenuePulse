# RevenuePulse PowerShell Development Launcher
param(
    [ValidateSet("all", "backend", "frontend", "etl", "test")]
    [string]$Mode = "all"
)

$ErrorActionPreference = "Stop"
$Py = ".\.venv\Scripts\python.exe"
if (-not (Test-Path $Py)) {
    throw "Virtual environment not found at .venv. Create it with: uv venv .venv --python 3.12"
}

switch ($Mode) {
    "etl" {
        & $Py -m backend.app.etl.pipeline
    }
    "test" {
        & $Py -m pytest -v backend/tests
    }
    "backend" {
        & $Py -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
    }
    "frontend" {
        & $Py -m streamlit run frontend/app.py --server.port 8501
    }
    "all" {
        Write-Host "Starting FastAPI backend on http://127.0.0.1:8000 ..."
        Start-Process -FilePath $Py -ArgumentList "-m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000" -NoNewWindow
        Start-Sleep -Seconds 3
        Write-Host "Starting Streamlit frontend on http://127.0.0.1:8501 ..."
        & $Py -m streamlit run frontend/app.py --server.port 8501
    }
}
