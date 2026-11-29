"""Start or reuse PostgreSQL, Qdrant, the API, and Vite on this workstation."""

import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import time
from urllib.error import URLError
from urllib.request import ProxyHandler, build_opener


ROOT = Path(__file__).resolve().parents[1]
VENV = ROOT / '.venv'
LOGS = VENV / 'run-logs'
HTTP = build_opener(ProxyHandler({}))
HIDDEN = subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
LOCAL_DATABASE_URL = 'postgresql+psycopg://erag:erag_local@127.0.0.1:5433/erag'


def ready(url, expected):
    try:
        with HTTP.open(url, timeout=3) as response:
            return expected in response.read().decode('utf-8')
    except (URLError, OSError, ValueError):
        return False


def port_open(port):
    with socket.socket() as connection:
        connection.settimeout(1)
        return connection.connect_ex(('127.0.0.1', port)) == 0


def ensure_local_postgres(env):
    data_dir = VENV / 'postgres-data'
    pg_ctl = VENV / 'pgsql' / 'bin' / 'pg_ctl.exe'
    if not (pg_ctl.is_file() and (data_dir / 'PG_VERSION').is_file()):
        if port_open(5433):
            print('PostgreSQL: using the existing service on 5433.', flush=True)
            return
        raise RuntimeError('Set DATABASE_URL for a running PostgreSQL database, or provision the project-local cluster. See README Windows setup prerequisites.')

    LOGS.mkdir(parents=True, exist_ok=True)
    log_path = LOGS / 'postgresql.log'
    setup_log_path = LOGS / 'postgresql-setup.log'
    command = [str(pg_ctl), '-D', str(data_dir)]
    options = dict(cwd=ROOT, env=env, stdin=subprocess.DEVNULL, creationflags=HIDDEN)
    running = subprocess.run([*command, 'status'], stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, **options)
    with setup_log_path.open('ab') as log:
        if running.returncode != 0:
            print('PostgreSQL: starting on 5433.', flush=True)
            started = subprocess.run(
                [*command, '-l', str(log_path), '-o', '-h 127.0.0.1 -p 5433', '-w', '-t', '30', 'start'],
                stdout=log, stderr=subprocess.STDOUT, **options,
            )
            if started.returncode != 0:
                raise RuntimeError(f'PostgreSQL did not start. Read {setup_log_path} and {log_path}')
        migrated = subprocess.run([sys.executable, '-m', 'alembic', 'upgrade', 'head'],
                                  stdout=log, stderr=subprocess.STDOUT, **options)
        if migrated.returncode != 0:
            raise RuntimeError(f'PostgreSQL schema upgrade failed. Read {setup_log_path}')
    print('PostgreSQL: ready on 5433.', flush=True)


def ensure_service(name, port, path, expected, command, cwd, env):
    url = f'http://127.0.0.1:{port}{path}'
    if ready(url, expected):
        print(f'{name}: already running on {port}; reusing it.', flush=True)
        return
    if port_open(port):
        raise RuntimeError(f'Port {port} is occupied, but {name} is not ready. Stop the conflicting service and retry.')
    if not command[0] or not Path(command[0]).is_file():
        raise RuntimeError(f'{name} runtime missing: {command[0]}. See README Windows setup prerequisites.')
    LOGS.mkdir(parents=True, exist_ok=True)
    log_path = LOGS / f'{name.lower()}.log'
    print(f'{name}: starting on {port}. Log: {log_path}', flush=True)
    with log_path.open('ab') as log:
        process = subprocess.Popen(
            command, cwd=cwd, env=env,
            stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
            creationflags=HIDDEN,
        )
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f'{name} exited with code {process.returncode}. Read {log_path}')
        if ready(url, expected):
            print(f'{name}: ready.', flush=True)
            return
        time.sleep(1)
    raise RuntimeError(f'{name} did not become ready. Read {log_path}')


def main():
    env = os.environ.copy()
    env.setdefault('DATABASE_URL', LOCAL_DATABASE_URL)
    env.update({
        'QDRANT_HOST': '127.0.0.1',
        'QDRANT_PORT': '6333',
        'QDRANT__SERVICE__HOST': '127.0.0.1',
        'HF_HOME': str(VENV / 'huggingface'),
        'NLTK_DATA': str(VENV / 'nltk_data'),
        'VITE_API_MODE': 'live',
        'VITE_API_BASE_URL': 'http://localhost:8000',
    })
    if env['DATABASE_URL'] == LOCAL_DATABASE_URL:
        ensure_local_postgres(env)
    qdrant_dir = VENV / 'local-qdrant'
    ensure_service('Qdrant', 6333, '/', 'qdrant - vector search engine',
                   [str(qdrant_dir / 'qdrant.exe'), '--disable-telemetry'], qdrant_dir, env)
    ensure_service('Backend', 8000, '/openapi.json', 'Enterprise RAG Knowledge Assistant API',
                   [sys.executable, '-m', 'uvicorn', 'backend.main:app', '--host', '127.0.0.1', '--port', '8000'], ROOT, env)
    vite = ROOT / 'frontend/node_modules/vite/bin/vite.js'
    if not ready('http://127.0.0.1:5173/', '/@vite/client') and not vite.is_file():
        raise RuntimeError('Frontend dependencies missing. Run npm install inside frontend first.')
    ensure_service('Frontend', 5173, '/', '/@vite/client',
                   [shutil.which('node'), str(vite), '--host', '0.0.0.0', '--port', '5173', '--strictPort'], ROOT / 'frontend', env)
    print('\nOpen http://localhost:5173/ (use this port for login).', flush=True)
    print('Services run in the background; rerun start-local.cmd after a reboot.', flush=True)


if __name__ == '__main__':
    try:
        main()
    except (OSError, RuntimeError) as error:
        print(f'\nStartup failed: {error}', file=sys.stderr)
        sys.exit(1)
