"""Unified CLI runner for RevenuePulse ETL, backend API, frontend UI, and anomaly detection."""

import argparse
import os
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent


def _python_exe() -> str:
    venv_py = PROJECT_ROOT / ".venv" / "Scripts" / "python.exe"
    if venv_py.exists():
        return str(venv_py)
    return sys.executable


def main() -> None:
    parser = argparse.ArgumentParser(description="RevenuePulse Project Runner")
    sub = parser.add_subparsers(dest="command", required=True)

    etl_p = sub.add_parser("etl", help="Run the ETL pipeline")
    etl_p.add_argument("--sample", action="store_true", help="Use data/sample instead of data/raw")
    etl_p.add_argument("--export-sample", action="store_true", help="Export data/sample subset")
    etl_p.add_argument("--skip-db", action="store_true", help="Transform & export CSVs without DB load")

    sub.add_parser("init-db", help="Initialize database schema and views")
    sub.add_parser("detect-anomalies", help="Run anomaly detection & persist results")

    be_p = sub.add_parser("backend", help="Start FastAPI Uvicorn server")
    be_p.add_argument("--host", default=os.getenv("API_HOST", "127.0.0.1"))
    be_p.add_argument("--port", type=int, default=int(os.getenv("API_PORT", "8000")))

    fe_p = sub.add_parser("frontend", help="Start Streamlit UI")
    fe_p.add_argument("--port", type=int, default=8501)

    sub.add_parser("test", help="Run pytest suite")

    args = parser.parse_args()
    py = _python_exe()

    if args.command == "etl":
        cmd = [py, "-m", "backend.app.etl.pipeline"]
        if args.sample:
            cmd.append("--sample")
        if args.export_sample:
            cmd.append("--export-sample")
        if args.skip_db:
            cmd.append("--skip-db")
        raise SystemExit(subprocess.call(cmd, cwd=PROJECT_ROOT))

    if args.command == "init-db":
        cmd = [
            py,
            "-c",
            "from backend.app.database.connection import initialize_database_schema; initialize_database_schema(); print('Database schema initialized.')",
        ]
        raise SystemExit(subprocess.call(cmd, cwd=PROJECT_ROOT))

    if args.command == "detect-anomalies":
        cmd = [
            py,
            "-c",
            "import json; from backend.app.anomaly_detection.anomaly_service import run_anomaly_detection; print(json.dumps(run_anomaly_detection()['severity_counts'], indent=2))",
        ]
        raise SystemExit(subprocess.call(cmd, cwd=PROJECT_ROOT))

    if args.command == "backend":
        cmd = [
            py,
            "-m",
            "uvicorn",
            "backend.app.main:app",
            "--host",
            args.host,
            "--port",
            str(args.port),
        ]
        raise SystemExit(subprocess.call(cmd, cwd=PROJECT_ROOT))

    if args.command == "frontend":
        cmd = [
            py,
            "-m",
            "streamlit",
            "run",
            "frontend/app.py",
            "--server.port",
            str(args.port),
        ]
        raise SystemExit(subprocess.call(cmd, cwd=PROJECT_ROOT))

    if args.command == "test":
        cmd = [py, "-m", "pytest", "-v", "backend/tests"]
        raise SystemExit(subprocess.call(cmd, cwd=PROJECT_ROOT))


if __name__ == "__main__":
    main()
