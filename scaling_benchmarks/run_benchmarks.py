"""Reproducible scalability and performance benchmark for San Diego CityLens.

Every measured operation calls the production implementation:

* database construction / cleaning / classification:
  ``backend.db.initialize``, ``backend.db.load_csv`` (incl. the SQL classification
  backfill in ``backend.service_classification.apply``) and
  ``collision_ingest.load_collisions``;
* dashboard, aggregation and map viewport: the real FastAPI router
  (``backend.main.app`` -> ``backend.explorer_api`` -> ``ExplorerStore``) called
  in-process over ASGI, so routing, validation, SQL and JSON serialization count;
* PostGIS spatial queries: ``backend.agent.tools.DatabaseTools.execute``;
* geocoding: ``backend.agent.user_locations.UserLocationResolver`` (live Census);
* Agent: ``backend.agent.workflow.Agent.chat`` (live OpenAI) and ``Agent.query``
  with a recording stub model (mocked LLM, real SQL) for size scaling.

Nothing here connects to the development database (port 54329). All databases
live in a separate, disposable Docker container (``citylens_bench``, port 54335).
Samples are drawn from the real CSVs with a fixed seed; no records are invented.

Usage (repository root, Windows PowerShell or bash):

    .venv/Scripts/python.exe scaling_benchmarks/run_benchmarks.py --phases all
    .venv/Scripts/python.exe scaling_benchmarks/run_benchmarks.py --phases report
    .venv/Scripts/python.exe scaling_benchmarks/run_benchmarks.py --teardown

Phases: prepare, build, interactive, index, agent_mock, geocode, agent_live, environment, report.
"""
from __future__ import annotations

import argparse
import asyncio
import contextlib
import csv
import io
import json
import math
import os
import random
import secrets
import statistics
import subprocess
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / 'backend'
BENCH = Path(__file__).resolve().parent
RESULTS = BENCH / 'results'
RAW = RESULTS / 'raw'
PLANS = RESULTS / 'plans'
WORK = ROOT / '.local' / 'benchmarks'          # git-ignored: samples, credentials
SAMPLES = WORK / 'samples'
STATE = WORK / 'bench.json'
GEOCODES = WORK / 'collision_geocodes.csv'      # read-only export of stored dev-DB geocodes
SR_CSV = BACKEND / 'Raw Data' / 'Get it done' / 'get_it_done_requests_CD1_datasd.csv'
COL_CSV = BACKEND / 'Raw Data' / 'Traffic collision' / 'pd_collisions_datasd.csv'
ADDRESSES = BACKEND / 'verification' / 'geocoding_benchmark' / 'addresses.csv'

sys.path[:0] = [str(ROOT), str(BACKEND)]  # backend.* package + collision_ingest's flat imports

SEED = 20261202
TIERS = [1000, 10000, 50000, 100000, 'full']
CONTAINER, PORT, VOLUME, IMAGE = 'citylens_bench', 54335, 'citylens_bench_pgdata', 'postgis/postgis:17-3.5'
ADMIN, READER = 'bench_admin', 'bench_reader'
Y2026 = ('2026-01-01T00:00:00-08:00', '2027-01-01T00:00:00-08:00')
ALL_TIME = ('2015-01-01T00:00:00-08:00', '2027-01-01T00:00:00-08:00')


# --------------------------------------------------------------------------- utilities
def log(*args):
    print(datetime.now().strftime('%H:%M:%S'), *args, flush=True)


def tier_name(tier):
    return 'full' if tier == 'full' else f'n{tier}'


def db_name(tier):
    return 'bench_' + tier_name(tier)


def write_jsonl(name, rows, mode='w'):
    RAW.mkdir(parents=True, exist_ok=True)
    with (RAW / f'{name}.jsonl').open(mode, encoding='utf-8') as f:
        for row in rows:
            f.write(json.dumps(row, default=str) + '\n')


def load_state():
    return json.loads(STATE.read_text()) if STATE.exists() else {}


def save_state(state):
    WORK.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state, indent=2, default=str))


def url(state, dbname, user=ADMIN):
    from psycopg.conninfo import make_conninfo
    if dbname == 'citylens' or str(PORT) == '54329':
        raise RuntimeError('Refusing the development database')
    password = state['admin_password'] if user == ADMIN else state['reader_password']
    return make_conninfo(host='127.0.0.1', port=PORT, dbname=dbname, user=user, password=password)


def summarize(values):
    import numpy as np
    arr = np.array(values, dtype=float)
    return dict(n=len(arr), median=float(np.median(arr)), p95=float(np.percentile(arr, 95)),
                min=float(arr.min()), max=float(arr.max()), std=float(arr.std(ddof=1)) if len(arr) > 1 else 0.0)


# --------------------------------------------------------------------------- container
def docker(*args, check=True):
    return subprocess.run(['docker', *args], capture_output=True, text=True, check=check)


def ensure_container():
    import psycopg
    state = load_state()
    running = docker('ps', '-q', '-f', f'name=^{CONTAINER}$').stdout.strip()
    if not running:
        exists = docker('ps', '-aq', '-f', f'name=^{CONTAINER}$').stdout.strip()
        if exists:
            docker('start', CONTAINER)
        else:
            state = dict(admin_password=secrets.token_hex(20), reader_password=secrets.token_hex(20))
            save_state(state)
            docker('run', '-d', '--name', CONTAINER, '-p', f'127.0.0.1:{PORT}:5432',
                   '-v', f'{VOLUME}:/var/lib/postgresql/data',
                   '-e', 'POSTGRES_DB=bench_postgres', '-e', f'POSTGRES_USER={ADMIN}',
                   '-e', f'POSTGRES_PASSWORD={state["admin_password"]}', IMAGE)
    for attempt in range(120):
        try:
            with psycopg.connect(url(state, 'bench_postgres'), connect_timeout=2) as conn:
                conn.execute('SELECT 1')
            break
        except psycopg.OperationalError:
            time.sleep(1)
    else:
        raise RuntimeError('Benchmark container did not become ready')
    with psycopg.connect(url(state, 'bench_postgres'), autocommit=True) as conn:
        if not conn.execute('SELECT 1 FROM pg_roles WHERE rolname=%s', (READER,)).fetchone():
            from psycopg import sql
            conn.execute(sql.SQL('CREATE ROLE {} LOGIN PASSWORD {}').format(
                sql.Identifier(READER), sql.Literal(state['reader_password'])))
    return state


def teardown():
    docker('rm', '-f', CONTAINER, check=False)
    docker('volume', 'rm', VOLUME, check=False)
    log('Removed benchmark container and volume')


# --------------------------------------------------------------------------- prepare
def prepare(args):
    """Nested fixed-seed simple random samples of real CSV rows (1k c 10k c ... c full)."""
    SAMPLES.mkdir(parents=True, exist_ok=True)
    if not GEOCODES.exists():
        raise SystemExit(f'Missing {GEOCODES}. Export stored collision geocodes read-only first (see scaling_benchmarks/README.md).')
    geocodes = {}
    with GEOCODES.open(encoding='utf-8-sig', newline='') as f:
        for row in csv.DictReader(f):
            geocodes[row['report_id']] = row
    summary = {'seed': SEED, 'datasets': {}}
    for dataset, source in (('service_requests', SR_CSV), ('traffic_collisions', COL_CSV)):
        with source.open(encoding='utf-8-sig', newline='') as f:
            total = sum(1 for _ in csv.DictReader(f))
        order = list(range(total))
        random.Random(f'{SEED}-{dataset}').shuffle(order)
        tiers = [t for t in TIERS if t == 'full' or t < total]
        chosen = {t: (set(order[:t]) if t != 'full' else None) for t in tiers}
        stats = {t: dict(rows=0, y2026=0, cd1_2026=0, located=0, names=Counter(), lat=[], lng=[], injured=0) for t in tiers}
        writers, handles = {}, []
        with source.open(encoding='utf-8-sig', newline='') as f:
            reader = csv.DictReader(f)
            for t in tiers:
                if t == 'full':
                    continue
                h = (SAMPLES / f'{dataset}_{tier_name(t)}.csv').open('w', encoding='utf-8', newline='')
                handles.append(h)
                writers[t] = csv.DictWriter(h, fieldnames=reader.fieldnames)
                writers[t].writeheader()
            for i, row in enumerate(reader):
                for t in tiers:
                    if t != 'full' and i not in chosen[t]:
                        continue
                    if t != 'full':
                        writers[t].writerow(row)
                    s = stats[t]
                    s['rows'] += 1
                    if dataset == 'service_requests':
                        year = row['date_requested'][:4] == '2026'
                        s['y2026'] += year
                        s['cd1_2026'] += year and row['council_district'].strip() == '1'
                        if row['lat'] and row['lng']:
                            s['located'] += 1
                            if year:
                                s['lat'].append(float(row['lat'])); s['lng'].append(float(row['lng']))
                        s['names'][' '.join(row['service_name'].split())] += 1
                    else:
                        g = geocodes.get(row['REPORT_ID'].strip(), {})
                        s['y2026'] += row['DATE_TIME'][:4] == '2026'
                        s['located'] += bool(g.get('lat'))
                        s['injured'] += row['INJURED'].strip() not in ('', '0')
                        s['names'][row['VIOLATION_TYPE'].strip()] += 1
        for h in handles:
            h.close()
        full_names = stats['full']['names']
        top = [n for n, _ in full_names.most_common(5)]
        out = []
        for t in tiers:
            s = stats[t]
            rec = dict(dataset=dataset, tier=tier_name(t), rows=s['rows'],
                       share_2026=round(s['y2026'] / s['rows'], 4),
                       share_located=round(s['located'] / s['rows'], 4),
                       **({'share_cd1_2026': round(s['cd1_2026'] / s['rows'], 4),
                           'median_lat_2026': round(statistics.median(s['lat']), 5) if s['lat'] else None,
                           'median_lng_2026': round(statistics.median(s['lng']), 5) if s['lng'] else None}
                          if dataset == 'service_requests' else {'share_injury': round(s['injured'] / s['rows'], 4)}),
                       distinct_categories=len(s['names']))
            for k, name in enumerate(top, 1):
                rec[f'top{k}_share'] = round(s['names'][name] / s['rows'], 4)
            out.append(rec)
        summary['datasets'][dataset] = dict(total_rows=total, tiers=[tier_name(t) for t in tiers],
                                            top_categories=top, representativeness=out)
        if dataset == 'service_requests':
            summary['center'] = dict(lat=statistics.median(stats['full']['lat']), lng=statistics.median(stats['full']['lng']))
            cd1 = Counter()
            with source.open(encoding='utf-8-sig', newline='') as f:
                for row in csv.DictReader(f):
                    if row['date_requested'][:4] == '2026' and row['council_district'].strip() == '1':
                        cd1[' '.join(row['service_name'].split())] += 1
            summary['top_2026_category'] = cd1.most_common(1)[0][0]
    (WORK / 'prepare.json').write_text(json.dumps(summary, indent=2))
    with (RESULTS / 'sample_representativeness.csv').open('w', newline='', encoding='utf-8') as f:
        rows = [r for d in summary['datasets'].values() for r in d['representativeness']]
        keys = list(dict.fromkeys(k for r in rows for k in r))
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader(); w.writerows(rows)
    log('Prepared samples', {d: v['total_rows'] for d, v in summary['datasets'].items()}, 'center', summary['center'])


def sample_path(dataset, tier):
    if tier == 'full':
        return SR_CSV if dataset == 'service_requests' else COL_CSV
    p = SAMPLES / f'{dataset}_{tier_name(tier)}.csv'
    return p if p.exists() else (SR_CSV if dataset == 'service_requests' else COL_CSV)


# --------------------------------------------------------------------------- build
class TimedConnection:
    """Delegating proxy that times the load_csv statements we need to separate."""
    def __init__(self, conn, marks):
        self._conn, self._marks = conn, marks

    def execute(self, query, *a, **k):
        started = time.perf_counter()
        result = self._conn.execute(query, *a, **k)
        text = query if isinstance(query, str) else ''
        key = ('upsert' if text.lstrip().startswith('INSERT INTO citylens.service_requests') else
               'analyze' if text.strip().startswith('ANALYZE') else None)
        if key:
            self._marks[key] = self._marks.get(key, 0) + (time.perf_counter() - started) * 1000
        return result

    def __getattr__(self, name):
        return getattr(self._conn, name)


def build_once(state, tier, args):
    import psycopg
    from backend import db, service_classification
    import collision_ingest
    name = db_name(tier)
    with psycopg.connect(url(state, 'bench_postgres'), autocommit=True) as conn:
        conn.execute(f'DROP DATABASE IF EXISTS {name} WITH (FORCE)')
        conn.execute(f'CREATE DATABASE {name}')
    marks = {}
    original_apply = service_classification.apply

    def timed_apply(conn, *a, **k):
        started = time.perf_counter()
        try:
            return original_apply(conn, *a, **k)
        finally:
            marks['classification'] = marks.get('classification', 0) + (time.perf_counter() - started) * 1000

    sr_path, col_path = sample_path('service_requests', tier), sample_path('traffic_collisions', tier)
    admin = url(state, name)
    total_start = time.perf_counter()
    with psycopg.connect(admin) as conn:                      # db.py init (own transaction)
        t = time.perf_counter(); db.initialize(conn); marks['init'] = (time.perf_counter() - t) * 1000
    service_classification.apply = timed_apply
    marks.pop('classification', None)                         # empty-table init backfill is part of 'init'
    try:
        with psycopg.connect(admin) as conn, contextlib.redirect_stdout(io.StringIO()) as out:   # db.py load
            t = time.perf_counter()
            db.load_csv(TimedConnection(conn, marks), sr_path)
            load_ms = (time.perf_counter() - t) * 1000
    finally:
        service_classification.apply = original_apply
    loaded = json.loads(out.getvalue().strip().splitlines()[-1])
    with psycopg.connect(admin) as conn:                      # collision_ingest.py (own transaction)
        t = time.perf_counter(); col = collision_ingest.load_collisions(conn, col_path)
        marks['collisions'] = (time.perf_counter() - t) * 1000
    with psycopg.connect(admin) as conn:                      # reviewed admin reader setup
        t = time.perf_counter(); conn.execute((BACKEND / 'sql' / 'setup_agent_reader.sql').read_text())
        conn.execute(f'GRANT citylens_agent_reader TO {READER}')
        marks['reader_setup'] = (time.perf_counter() - t) * 1000
    total = (time.perf_counter() - total_start) * 1000
    staging = load_ms - marks.get('upsert', 0) - marks.get('classification', 0) - marks.get('analyze', 0)
    return dict(tier=tier_name(tier), sr_records=loaded['distinct_requests'], sr_source_rows=loaded['source_rows'],
                collision_records=col['distinct_reports'], total_ms=total, init_ms=marks['init'],
                sr_load_ms=load_ms, staging_validation_ms=staging, upsert_ms=marks.get('upsert', 0),
                classification_ms=marks.get('classification', 0), analyze_ms=marks.get('analyze', 0),
                collision_load_ms=marks['collisions'], reader_setup_ms=marks['reader_setup'],
                cleaning_classification_ms=staging + marks.get('classification', 0),
                classification_changed_rows=loaded['classification']['changed_rows'])


def restore_geocodes(state, tier):
    """Copy stored dev-DB geocodes onto the loaded collision rows (harness step, timed separately)."""
    import psycopg
    started = time.perf_counter()
    with psycopg.connect(url(state, db_name(tier))) as conn:
        # Same precision-constraint migration the development DB received with the
        # approved SanGIS deployment (intersection_approximate positions).
        conn.execute((BACKEND / 'sangis_topology' / 'deploy.sql').read_text(encoding='utf-8'))
        conn.execute('''CREATE TEMP TABLE geo (report_id text, geocode_status text, geocode_provider text,
            geocode_precision text, geocoded_at timestamptz, lat float8, lng float8) ON COMMIT DROP''')
        with conn.cursor().copy('COPY geo FROM STDIN WITH (FORMAT csv, HEADER true)') as copy:
            copy.write(GEOCODES.read_bytes())
        n = conn.execute('''UPDATE citylens.traffic_collisions c SET
            geocode_status=g.geocode_status, geocode_provider=g.geocode_provider,
            geocode_precision=g.geocode_precision, geocoded_at=g.geocoded_at,
            location=CASE WHEN g.lat IS NOT NULL THEN ST_SetSRID(ST_MakePoint(g.lng,g.lat),4326)::geography END
            FROM geo g WHERE g.report_id=c.report_id''').rowcount
        conn.execute('ANALYZE citylens.traffic_collisions')
    return n, (time.perf_counter() - started) * 1000


def build(args):
    state = ensure_container()
    rows = []
    for tier in args.tiers:
        for rep in range(args.build_warmup + args.build_runs):
            result = build_once(state, tier, args)
            result.update(rep=rep, warmup=rep < args.build_warmup)
            rows.append(result)
            log('build', tier_name(tier), 'rep', rep, f"{result['total_ms']/1000:.1f}s",
                f"clean+classify {result['cleaning_classification_ms']/1000:.1f}s")
        n, ms = restore_geocodes(state, tier)
        rows.append(dict(tier=tier_name(tier), step='restore_stored_geocodes', updated=n, ms=ms))
    write_jsonl('build', rows)


# --------------------------------------------------------------------------- interactive (Explorer + SQL tools)
def viewport(lat, lng, zoom, width_px=1280, height_px=800):
    """Leaflet-equivalent Web-Mercator viewport for a 1280x800 px map."""
    deg = 360 / (256 * 2 ** zoom)
    w, h = width_px * deg, height_px * deg * math.cos(math.radians(lat))
    return dict(west=round(lng - w / 2, 6), east=round(lng + w / 2, 6), south=round(lat - h / 2, 6),
                north=round(lat + h / 2, 6), zoom=zoom)


def explorer_scenarios(prep):
    c, cat = prep['center'], prep['top_2026_category']
    s = [
        ('dashboard_filtering', 'requests_default', '/api/v1/explorer/requests', {'limit': 20}),
        ('dashboard_filtering', 'requests_category_status', '/api/v1/explorer/requests', {'limit': 20, 'category': cat, 'status': 'Closed'}),
        ('dashboard_filtering', 'requests_collisions', '/api/v1/explorer/requests', {'limit': 20, 'dataset': 'traffic_collisions'}),
        ('statistical_aggregation', 'summary_default', '/api/v1/explorer/summary', {}),
        ('statistical_aggregation', 'summary_category', '/api/v1/explorer/summary', {'category': cat}),
        ('statistical_aggregation', 'summary_collisions', '/api/v1/explorer/summary', {'dataset': 'traffic_collisions'}),
        ('statistical_aggregation', 'comparisons_monthly', '/api/v1/explorer/comparisons/monthly', {}),
        ('statistical_aggregation', 'comparisons_community', '/api/v1/explorer/comparisons/community', {}),
    ]
    for z in (11, 13, 15, 17):
        s.append(('map_viewport', f'map_z{z}', '/api/v1/explorer/map', viewport(c['lat'], c['lng'], z)))
    for z in (11, 13):
        s.append(('map_viewport', f'map_collisions_z{z}', '/api/v1/explorer/map',
                  {**viewport(c['lat'], c['lng'], z), 'dataset': 'traffic_collisions'}))
    return s


def tool_calls(prep):
    from backend.agent.tools import ToolCall
    from backend.agent.models import Location, TimeRange
    c = prep['center']
    base = dict(location=Location(id='A', latitude=c['lat'], longitude=c['lng']), radius_meters=800,
                time_range=TimeRange(start=Y2026[0], end=Y2026[1]), period='month', limit=100)
    return [('count_service_requests_800m', ToolCall(name='count_service_requests', **base)),
            ('aggregate_service_requests_800m', ToolCall(name='aggregate_service_requests', **base)),
            ('aggregate_traffic_collisions_800m', ToolCall(name='aggregate_traffic_collisions', **base))]


async def measure_http(client, path, params, runs, warmup):
    out = []
    for i in range(warmup + runs):
        started = time.perf_counter()
        r = await client.get(path, params=params)
        ms = (time.perf_counter() - started) * 1000
        if r.status_code != 200:
            raise RuntimeError(f'{path} {params} -> {r.status_code} {r.text[:200]}')
        body = r.json()
        out.append(dict(warmup=i < warmup, ms=ms, bytes=len(r.content), status=r.status_code,
                        total=body.get('total') if isinstance(body, dict) else None,
                        mode=body.get('mode') if isinstance(body, dict) else None,
                        items=len(body['items']) if isinstance(body, dict) and 'items' in body else
                              (len(body['data']) if isinstance(body, dict) and 'data' in body else None)))
    return out


def interactive(args):
    import httpx
    import psycopg
    from backend.main import app
    from backend.explorer_api import get_store
    from backend.explorer_store import ExplorerStore
    from backend.agent.tools import DatabaseTools
    state = ensure_container()
    prep = json.loads((WORK / 'prepare.json').read_text())
    rows = []

    async def run_tier(tier, reader):
        app.dependency_overrides[get_store] = lambda: ExplorerStore(reader)
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url='http://bench', timeout=60) as client:
            for operation, scenario, path, params in explorer_scenarios(prep):
                for r in await measure_http(client, path, params, args.runs, args.warmup):
                    rows.append(dict(tier=tier_name(tier), operation=operation, scenario=scenario, **r))
                log('interactive', tier_name(tier), scenario,
                    f"median {statistics.median([r['ms'] for r in rows[-args.runs:]]):.0f} ms")
            # Whole dashboard refresh after a filter change (frontend refreshAll: concurrent panels).
            c = prep['center']
            panels = [('/api/v1/explorer/summary', {}), ('/api/v1/explorer/map', viewport(c['lat'], c['lng'], 13)),
                      ('/api/v1/explorer/requests', {'limit': 20}), ('/api/v1/explorer/comparisons/monthly', {}),
                      ('/api/v1/explorer/comparisons/community', {})]
            for i in range(args.warmup + args.runs):
                started = time.perf_counter()
                responses = await asyncio.gather(*(client.get(p, params=q) for p, q in panels))
                ms = (time.perf_counter() - started) * 1000
                assert all(r.status_code == 200 for r in responses)
                rows.append(dict(tier=tier_name(tier), operation='dashboard_refresh_concurrent', scenario='all_panels',
                                 warmup=i < args.warmup, ms=ms, bytes=sum(len(r.content) for r in responses)))
        app.dependency_overrides.clear()

    for tier in args.tiers:
        reader = url(state, db_name(tier), READER)
        asyncio.run(run_tier(tier, reader))
        tools = DatabaseTools(reader)
        for scenario, call in tool_calls(prep):
            for i in range(args.warmup + args.runs):
                started = time.perf_counter()
                result = tools.execute(call)
                ms = (time.perf_counter() - started) * 1000
                if result.status != 'ok':
                    raise RuntimeError(f'{scenario}: {result.status} {result.error_code}')
                rows.append(dict(tier=tier_name(tier), operation='postgis_spatial', scenario=scenario,
                                 warmup=i < args.warmup, ms=ms, rows=len(result.rows),
                                 bytes=len(json.dumps(result.rows, default=str))))
            log('interactive', tier_name(tier), scenario, f"median {statistics.median([r['ms'] for r in rows[-args.runs:]]):.0f} ms")
        # Decomposition of a tool call: the spatial SQL alone vs the dataset-wide metadata it also runs.
        c = prep['center']
        components = [
            ('sql_count_service_requests_only', 'SELECT citylens.count_service_requests(%s,%s,800,%s,%s,false)',
             (c['lat'], c['lng'], *Y2026)),
            ('sql_aggregate_traffic_collisions_only',
             "SELECT * FROM citylens.aggregate_traffic_collisions(%s,%s,%s,%s,800,NULL,NULL,NULL,NULL,NULL,NULL,NULL,'month','America/Los_Angeles')",
             (*Y2026, c['lat'], c['lng'])),
            ('sql_dataset_metadata_service_requests', "SELECT citylens.get_dataset_metadata('service_requests')", ()),
            ('sql_dataset_metadata_traffic_collisions', "SELECT citylens.get_dataset_metadata('traffic_collisions')", ()),
            ('connect_and_reader_check', None, ()),
        ]
        from backend.agent.tools import ensure_reader
        for scenario, statement, params in components:
            for i in range(args.warmup + args.runs):
                started = time.perf_counter()
                with psycopg.connect(reader, connect_timeout=3) as conn:
                    conn.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
                    if statement is None:
                        ensure_reader(conn)
                        ms = (time.perf_counter() - started) * 1000
                    else:
                        started = time.perf_counter()
                        conn.execute(statement, params).fetchall()
                        ms = (time.perf_counter() - started) * 1000
                rows.append(dict(tier=tier_name(tier), operation='tool_component', scenario=scenario,
                                 warmup=i < args.warmup, ms=ms))
    write_jsonl('interactive', rows)
    threshold_check(state, prep, args.tiers[-1])


def threshold_check(state, prep, tier):
    """Bisect a viewport around the center to observe the 700-record point/cluster switch."""
    from backend.explorer_store import ExplorerStore
    from backend.explorer_models import Bounds, ExplorerFilters
    store = ExplorerStore(url(state, db_name(tier), READER))
    c = prep['center']

    def probe(half):
        b = Bounds(west=c['lng'] - half, east=c['lng'] + half, south=c['lat'] - half * .8, north=c['lat'] + half * .8)
        r = store.map(ExplorerFilters(), b, 15)
        return dict(half_width_deg=half, total=r['total'], mode=r['mode'], items=len(r['items']),
                    rendered_records=sum(i.get('count', 1) for i in r['items']))

    lo, hi = 1e-4, 0.5
    lo_r, hi_r = probe(lo), probe(hi)
    for _ in range(40):
        mid = (lo + hi) / 2
        r = probe(mid)
        if r['total'] <= 700:
            lo, lo_r = mid, r
        else:
            hi, hi_r = mid, r
        if hi_r['total'] - lo_r['total'] <= 1:
            break
    result = dict(tier=tier_name(tier), threshold=700, at_or_below=lo_r, above=hi_r,
                  passed=lo_r['mode'] == 'points' and lo_r['items'] == lo_r['total'] <= 700
                  and hi_r['mode'] == 'clusters' and hi_r['rendered_records'] == hi_r['total'])
    (RESULTS / 'threshold_check.json').write_text(json.dumps(result, indent=2))
    log('700-threshold check', result)


# --------------------------------------------------------------------------- spatial index A/B
def index_experiment(args):
    import psycopg
    from datetime import datetime as dt
    state = ensure_container()
    prep = json.loads((WORK / 'prepare.json').read_text())
    c = prep['center']
    PLANS.mkdir(parents=True, exist_ok=True)
    start, end = dt.fromisoformat(ALL_TIME[0]), dt.fromisoformat(ALL_TIME[1])
    queries = {
        'service_requests_800m': (
            'SELECT citylens.count_service_requests(%s,%s,800,%s,%s,false)', (c['lat'], c['lng'], start, end),
            '''SELECT count(*) FROM citylens.service_requests r WHERE r.requested_at >= %s AND r.requested_at < %s
               AND ST_DWithin(r.location, ST_SetSRID(ST_MakePoint(%s,%s),4326)::geography, 800)''',
            (start, end, c['lng'], c['lat']), 'citylens.service_requests_location_idx'),
        'traffic_collisions_800m': (
            "SELECT * FROM citylens.aggregate_traffic_collisions(%s,%s,%s,%s,800,NULL,NULL,NULL,NULL,NULL,NULL,NULL,'month','America/Los_Angeles')",
            (start, end, c['lat'], c['lng']),
            '''SELECT date_trunc('month', c.occurred_at, 'America/Los_Angeles'), count(*), count(c.location)
               FROM citylens.traffic_collisions c WHERE c.occurred_at >= %s AND c.occurred_at < %s
               AND ST_DWithin(c.location, ST_SetSRID(ST_MakePoint(%s,%s),4326)::geography, 800) GROUP BY 1 ORDER BY 1''',
            (start, end, c['lng'], c['lat']), 'citylens.collision_location_idx'),
    }
    rows = []
    for tier in args.tiers:
        with psycopg.connect(url(state, db_name(tier))) as conn:   # one transaction, always rolled back
            cur = psycopg.ClientCursor(conn)
            for variant in ('with_gist_index', 'without_gist_index'):
                if variant == 'without_gist_index':
                    for _, (_, _, _, _, index) in queries.items():
                        cur.execute(f'DROP INDEX {index}')
                for name, (statement, params, explain_sql, explain_params, _) in queries.items():
                    for i in range(args.warmup + args.runs):
                        started = time.perf_counter()
                        cur.execute(statement, params); cur.fetchall()
                        rows.append(dict(tier=tier_name(tier), query=name, variant=variant, warmup=i < args.warmup,
                                         ms=(time.perf_counter() - started) * 1000))
                    cur.execute('EXPLAIN (ANALYZE, BUFFERS) ' + explain_sql, explain_params)
                    plan = '\n'.join(r[0] for r in cur.fetchall())
                    (PLANS / f'{tier_name(tier)}_{name}_{variant}.txt').write_text(plan, encoding='utf-8')
                    log('index', tier_name(tier), name, variant,
                        f"median {statistics.median([r['ms'] for r in rows[-args.runs:]]):.1f} ms")
            conn.rollback()
    write_jsonl('index', rows)
    explain_explorer(state, prep, args.tiers[-1])
    trace_function_plans(state, prep, args.tiers[-1])


def trace_function_plans(state, prep, tier):
    """auto_explain of statements *inside* the production SQL functions (as executed,
    after plpgsql switches to its cached generic plan), written to results/plans."""
    import psycopg
    c = prep['center']
    calls = {
        'aggregate_traffic_collisions': ("SELECT * FROM citylens.aggregate_traffic_collisions(%s,%s,%s,%s,800,NULL,NULL,NULL,NULL,"
                                         "NULL,NULL,NULL,'month','America/Los_Angeles')", (*ALL_TIME, c['lat'], c['lng'])),
        'count_service_requests': ('SELECT citylens.count_service_requests(%s,%s,800,%s,%s,false)', (c['lat'], c['lng'], *ALL_TIME)),
        'get_dataset_metadata': ("SELECT citylens.get_dataset_metadata('service_requests')", ()),
    }
    with psycopg.connect(url(state, db_name(tier))) as conn:
        notes = []
        conn.add_notice_handler(lambda d: notes.append(d.message_primary))
        conn.execute("LOAD 'auto_explain'")
        for key, value in (('log_min_duration', '0'), ('log_nested_statements', 'on'), ('log_analyze', 'on'),
                           ('log_buffers', 'on'), ('log_level', 'notice')):
            conn.execute(f"SET auto_explain.{key} = '{value}'")
        for name, (statement, params) in calls.items():
            for _ in range(7):      # plpgsql uses custom plans for 5 calls, then may switch to a generic plan
                notes.clear()
                conn.execute(statement, params).fetchall()
            (PLANS / f'{tier_name(tier)}_function_{name}_nested_plans.txt').write_text(
                '\n\n-----\n\n'.join(notes), encoding='utf-8')
        conn.rollback()


def explain_explorer(state, prep, tier):
    """EXPLAIN ANALYZE of the Explorer's actual SQL at full size (read-only reader)."""
    import psycopg
    from backend.explorer_store import selection
    from backend.explorer_models import Bounds, ExplorerFilters
    c = prep['center']
    v = viewport(c['lat'], c['lng'], 11)
    bounds = Bounds(**{k: v[k] for k in ('west', 'south', 'east', 'north')})
    base, args = selection(ExplorerFilters())
    mbase, margs = selection(ExplorerFilters(), bounds)
    cell = max(360 / (2 ** 11) * .12, (bounds.east - bounds.west) / 30, (bounds.north - bounds.south) / 30)
    statements = {
        'summary_totals': (f'''WITH records AS ({base}) SELECT count(*) AS total, count(*) FILTER (WHERE status='Closed'),
            count(DISTINCT community) FROM records''', args),
        'requests_page': (f'WITH records AS ({base}) SELECT * FROM records ORDER BY requested DESC,id LIMIT 20 OFFSET 0', args),
        'map_z11_clusters': (f'''WITH records AS ({mbase}) SELECT count(*),avg(lat),avg(lng) FROM records
            GROUP BY floor((lng+180)/%s),floor((lat+90)/%s)''', [*margs, cell, cell]),
    }
    with psycopg.connect(url(state, db_name(tier), READER)) as conn:
        conn.execute('SET TRANSACTION READ ONLY')
        cur = psycopg.ClientCursor(conn)
        for name, (statement, params) in statements.items():
            cur.execute('EXPLAIN (ANALYZE, BUFFERS) ' + statement, params)
            (PLANS / f'{tier_name(tier)}_explorer_{name}.txt').write_text('\n'.join(r[0] for r in cur.fetchall()), encoding='utf-8')


# --------------------------------------------------------------------------- agent (mocked LLM, real SQL)
def agent_cases(prep):
    from backend.agent.models import Location, Plan, QueryRequest, TimeRange, ServiceRequestAggregation
    c = prep['center']
    a = Location(id='A', latitude=c['lat'], longitude=c['lng'])
    b = Location(id='B', latitude=c['lat'] + 0.018, longitude=c['lng'] + 0.018)
    tr = TimeRange(start=Y2026[0], end=Y2026[1])
    return [
        ('request_count', QueryRequest(question='How many service requests were reported here?', locations=[a], time_range=tr),
         Plan(intent='request_count', tools=['count_service_requests'])),
        ('service_breakdown', QueryRequest(question='Break down service requests by service name here.', locations=[a], time_range=tr),
         Plan(intent='location_summary', tools=['aggregate_service_requests'],
              service_request_aggregation=ServiceRequestAggregation(group_by='service_name'))),
        ('collision_trend', QueryRequest(question='Show the monthly traffic collision trend here.', locations=[a], time_range=tr),
         Plan(intent='collision_trend', tools=['aggregate_traffic_collisions'])),
        ('compare_two_locations', QueryRequest(question='Compare service requests and traffic collisions at A and B.',
                                               locations=[a, b], time_range=tr),
         Plan(intent='compare_locations', tools=['count_service_requests', 'aggregate_traffic_collisions'])),
    ]


class RecordingModel:
    """Stub LLM: returns a fixed plan and the identity ordering. MOCKED - no provider call.

    compose() builds exactly the payload OpenAIModel.compose sends to the provider,
    so its size is the real 'data passed to the LLM' for composition."""
    def __init__(self, plan):
        self.plan_obj, self.payloads = plan, {}

    async def plan(self, request):
        self.payloads['plan_input_bytes'] = len(request.model_dump_json())
        return self.plan_obj

    async def compose(self, claims):
        from backend.agent.models import Composition
        summary = [{'claim_id': c.claim_id, 'kind': c.claim_type, 'metric': c.metric, 'value': c.value} for c in claims]
        self.payloads['compose_input_bytes'] = len(json.dumps(summary, default=str))
        self.payloads['claims'] = len(claims)
        return Composition(ordered_claim_ids=[c.claim_id for c in claims], introduction='records_only')


def agent_mock(args):
    from backend.agent.settings import Settings
    from backend.agent.tools import DatabaseTools
    from backend.agent.workflow import Agent
    state = ensure_container()
    prep = json.loads((WORK / 'prepare.json').read_text())
    rows = []
    for tier in args.tiers:
        reader = url(state, db_name(tier), READER)
        settings = Settings(database_url=reader)
        for case, request, plan in agent_cases(prep):
            model = RecordingModel(plan)
            agent = Agent(model, DatabaseTools(reader), settings)
            for i in range(args.warmup + args.runs):
                started = time.perf_counter()
                response = asyncio.run(agent.query(request))
                ms = (time.perf_counter() - started) * 1000
                if response.status == 'error':
                    raise RuntimeError(f'{case}: {response.limitation_codes}')
                rows.append(dict(tier=tier_name(tier), case=case, warmup=i < args.warmup, ms=ms,
                                 db_tool_ms=sum(t.elapsed_ms for t in response.tool_calls),
                                 tool_calls=len(response.tool_calls),
                                 tool_result_rows=sum(len(t.result_rows) for t in response.tool_calls),
                                 tool_result_bytes=sum(len(json.dumps(t.result_rows, default=str)) for t in response.tool_calls),
                                 response_bytes=len(response.model_dump_json()), llm_mocked=True, **model.payloads))
            log('agent_mock', tier_name(tier), case, f"median {statistics.median([r['ms'] for r in rows[-args.runs:]]):.0f} ms",
                'compose bytes', rows[-1]['compose_input_bytes'])
    write_jsonl('agent_mock', rows)


# --------------------------------------------------------------------------- live geocoding
def address_proposals():
    from backend.agent.location_models import AddressProposal
    out = []
    with ADDRESSES.open(encoding='utf-8', newline='') as f:
        for row in csv.DictReader(f):
            out.append(AddressProposal(id='A', source_quote=row['input_address'], house_number=row['house_number'],
                street_name=row['street_name'], street_suffix=row['street_suffix'] or None,
                direction=row['direction'] or None, post_direction=row['post_direction'] or None,
                city=row['city'] or None, state='CA', postal_code=row['postal_code'] or None))
    return out


def geocode(args):
    from backend.agent.settings import Settings
    from backend.agent.user_locations import UserLocationResolver
    resolver = UserLocationResolver(Settings())       # no Google/POI keys: Census -> SanGIS only
    proposals = address_proposals()
    rows = []
    for i, proposal in enumerate(proposals[:2] + proposals):
        started = time.perf_counter()
        try:
            result = resolver.resolve(proposal)
            status, provider = result.status, (result.candidates[0].provider if result.candidates else result.metadata.get('provider'))
        except Exception as exc:  # recorded, never dropped
            status, provider = 'exception:' + type(exc).__name__, None
        rows.append(dict(address_index=i - 2, warmup=i < 2, ms=(time.perf_counter() - started) * 1000,
                         status=status, provider=provider, live=True))
        log('geocode', rows[-1]['status'], f"{rows[-1]['ms']:.0f} ms")
    write_jsonl('geocode', rows)


# --------------------------------------------------------------------------- live agent
LIVE_QUESTIONS = [
    'How many Get It Done service requests were reported within 800 meters of 7555 Draper Ave, La Jolla in 2026?',
    'How many traffic collisions happened near 9500 Gilman Dr, La Jolla in 2026?',
    'Show the monthly traffic collision counts near 8720 Costa Verde Blvd, San Diego in 2026.',
    'Compare service requests near 7555 Draper Ave, La Jolla and 9065 Sydney Ct, San Diego in 2026.',
    'How many pothole reports were made near 4275 Cass St, San Diego in 2026?',
]
LLM_PHASE = {'InterpretationOutput': 'llm_interpretation', 'PlanOutput': 'llm_planning', 'Composition': 'llm_composition'}


def agent_live(args):
    from backend.config import load_environment
    from backend.agent.llm import OpenAIModel
    from backend.agent.settings import Settings
    from backend.agent.tools import DatabaseTools
    from backend.agent.workflow import Agent
    from backend.agent.location_models import ChatTurn
    from backend.agent.models import TimeRange
    state = ensure_container()
    load_environment()   # OpenAI key/model only; database URLs from .env are NOT used
    key, model_name = os.getenv('OPENAI_API_KEY'), os.getenv('OPENAI_MODEL')
    if not key or not model_name:
        write_jsonl('agent_live', [dict(blocked='OPENAI_API_KEY/OPENAI_MODEL not configured')])
        log('agent_live blocked: no OpenAI configuration'); return
    reader = url(state, db_name(args.tiers[-1]), READER)
    settings = Settings(database_url=reader, openai_api_key=key, model=model_name)
    model = OpenAIModel(settings)
    agent = Agent(model, DatabaseTools(reader), settings)
    current = {}

    def add(phase, ms):
        current.setdefault(phase, []).append(ms)

    original_parse = model._parse

    async def timed_parse(prompt, content, schema):
        started = time.perf_counter()
        try:
            return await original_parse(prompt, content, schema)
        finally:
            phase = LLM_PHASE.get(schema.__name__, 'llm_other')
            add(phase, (time.perf_counter() - started) * 1000)
            current.setdefault('llm_input_chars', []).append(len(prompt) + len(content))
            current.setdefault('llm_calls', []).append(schema.__name__)
    model._parse = timed_parse
    geocoder = agent.conversations.geocoder
    original_resolve = geocoder.resolve

    def timed_resolve(address):
        started = time.perf_counter()
        try:
            return original_resolve(address)
        finally:
            add('geocoding', (time.perf_counter() - started) * 1000)
    geocoder.resolve = timed_resolve
    original_execute = agent.tools.execute

    def timed_execute(call):
        started = time.perf_counter()
        try:
            return original_execute(call)
        finally:
            add('db_tools', (time.perf_counter() - started) * 1000)
    agent.tools.execute = timed_execute
    tr = TimeRange(start=Y2026[0], end=Y2026[1])

    async def one(question):
        turn = ChatTurn(action='ask', message=question, confirmation_policy='conditional', radius_meters=800,
                        time_range=tr, operation='new_query')
        started = time.perf_counter()
        reply = await agent.chat(turn)
        extra_turns = 0
        while reply.status in {'needs_confirmation', 'needs_candidate_confirmation'} and extra_turns < 2:
            extra_turns += 1   # system time of the follow-up confirmation is included; user think-time is not
            choices = {k: v[0].candidate_id for k, v in reply.candidates.items() if v}
            action = 'choose_candidates' if reply.status == 'needs_candidate_confirmation' else 'confirm'
            reply = await agent.chat(ChatTurn(action=action, conversation_id=reply.conversation_id,
                                              revision=reply.revision, candidate_choices=choices,
                                              confirmation_policy='conditional'))
        return reply, (time.perf_counter() - started) * 1000, extra_turns

    rows = []
    schedule = [LIVE_QUESTIONS[i % len(LIVE_QUESTIONS)] for i in range(args.live_warmup + args.live_runs)]
    for i, question in enumerate(schedule):
        current.clear()
        try:
            reply, ms, extra = asyncio.run(one(question))
            status = reply.status + (':' + reply.result.status if reply.result else '')
            payload = len(reply.model_dump_json())
        except Exception as exc:
            ms, extra, status, payload = float('nan'), 0, 'exception:' + type(exc).__name__, None
        phases = {k: sum(v) for k, v in current.items() if k not in ('llm_input_chars', 'llm_calls')}
        rows.append(dict(run=i, tier=tier_name(args.tiers[-1]), warmup=i < args.live_warmup, question=LIVE_QUESTIONS.index(question), ms=ms,
                         status=status, confirmation_turns=extra, response_bytes=payload, live=True, model=model_name,
                         llm_calls=current.get('llm_calls', []), llm_input_chars=sum(current.get('llm_input_chars', [])),
                         **{f'{k}_ms': v for k, v in phases.items()}))
        log('agent_live', i, status, f'{ms:.0f} ms', {k: round(v) for k, v in phases.items()})
    write_jsonl('agent_live', rows)


# --------------------------------------------------------------------------- environment
def environment(args):
    import ctypes
    import platform
    import psycopg
    from importlib.metadata import version
    state = ensure_container()

    class MEM(ctypes.Structure):
        _fields_ = [('dwLength', ctypes.c_ulong), ('dwMemoryLoad', ctypes.c_ulong), ('ullTotalPhys', ctypes.c_ulonglong),
                    ('a', ctypes.c_ulonglong), ('b', ctypes.c_ulonglong), ('c', ctypes.c_ulonglong),
                    ('d', ctypes.c_ulonglong), ('e', ctypes.c_ulonglong), ('f', ctypes.c_ulonglong)]
    ram = None
    if os.name == 'nt':
        m = MEM(); m.dwLength = ctypes.sizeof(MEM); ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
        ram = round(m.ullTotalPhys / 2 ** 30, 1)
    cpu = subprocess.run(['powershell', '-NoProfile', '-Command', '(Get-CimInstance Win32_Processor).Name'],
                         capture_output=True, text=True).stdout.strip() if os.name == 'nt' else platform.processor()
    disk = subprocess.run(['powershell', '-NoProfile', '-Command',
                           '(Get-PhysicalDisk | Select-Object -First 3 FriendlyName,MediaType | ConvertTo-Json -Compress)'],
                          capture_output=True, text=True).stdout.strip() if os.name == 'nt' else None
    dinfo = docker('info', '--format', '{{json .}}').stdout
    d = json.loads(dinfo) if dinfo else {}
    with psycopg.connect(url(state, db_name('full'))) as conn:
        pg = conn.execute('SELECT version()').fetchone()[0]
        postgis = conn.execute('SELECT postgis_lib_version()').fetchone()[0]
        settings = dict(conn.execute('''SELECT name, setting || coalesce(unit,'') FROM pg_settings WHERE name IN
            ('shared_buffers','work_mem','effective_cache_size','max_parallel_workers_per_gather','jit','random_page_cost')''').fetchall())
        sizes = dict(conn.execute('''SELECT relname, pg_size_pretty(pg_total_relation_size(c.oid)) FROM pg_class c
            JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='citylens' AND relkind='r' ''').fetchall())
    git = subprocess.run(['git', '-C', str(ROOT), 'rev-parse', 'HEAD'], capture_output=True, text=True).stdout.strip()
    dirty = subprocess.run(['git', '-C', str(ROOT), 'status', '--porcelain'], capture_output=True, text=True).stdout.strip()
    from backend.config import load_environment
    load_environment()
    env = dict(recorded_at=datetime.now(timezone.utc).isoformat(), git_commit=git, git_worktree_dirty=bool(dirty),
               host=dict(os=platform.platform(), cpu=cpu, logical_cpus=os.cpu_count(), ram_gib=ram, disks=disk),
               python=sys.version.split()[0],
               packages={p: version(p) for p in ('psycopg', 'fastapi', 'httpx', 'pydantic', 'langgraph', 'openai', 'numpy', 'matplotlib')},
               docker=dict(server=d.get('ServerVersion'), os=d.get('OperatingSystem'), kernel=d.get('KernelVersion'),
                           cpus=d.get('NCPU'), mem_gib=round(d.get('MemTotal', 0) / 2 ** 30, 1)),
               database=dict(image=IMAGE, postgres=pg, postgis=postgis, settings=settings,
                             full_size_table_sizes=sizes, storage=f'Docker named volume {VOLUME} (WSL2 ext4)'),
               llm=dict(provider='OpenAI Responses API', model=os.getenv('OPENAI_MODEL')),
               geocoder='US Census Geocoder (public), SanGIS fallback; no Google/POI keys in benchmark settings',
               sampling=dict(seed=SEED, method='nested simple random sample of CSV rows, original order preserved'),
               repetitions=dict(build_warmup=args.build_warmup, build_runs=args.build_runs, warmup=args.warmup, runs=args.runs,
                                live_warmup=args.live_warmup, live_runs=args.live_runs),
               timer='time.perf_counter, client side, in-process ASGI for HTTP endpoints')
    (RESULTS / 'environment.json').write_text(json.dumps(env, indent=2))
    log('environment recorded')


# --------------------------------------------------------------------------- main
PHASES = ['prepare', 'build', 'interactive', 'index', 'agent_mock', 'geocode', 'agent_live', 'environment', 'report']


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--phases', default='all', help='comma-separated subset of ' + ','.join(PHASES))
    parser.add_argument('--tiers', default='1000,10000,50000,100000,full')
    parser.add_argument('--build-runs', type=int, default=5)
    parser.add_argument('--build-warmup', type=int, default=1)
    parser.add_argument('--runs', type=int, default=30)
    parser.add_argument('--warmup', type=int, default=5)
    parser.add_argument('--live-runs', type=int, default=30, help='measured live Agent turns (OpenAI cost!)')
    parser.add_argument('--live-warmup', type=int, default=2)
    parser.add_argument('--skip-live', action='store_true', help='skip geocode and agent_live (no external calls)')
    parser.add_argument('--teardown', action='store_true', help='remove the benchmark container and volume')
    args = parser.parse_args()
    if args.teardown:
        teardown(); return
    args.tiers = [t if t == 'full' else int(t) for t in args.tiers.split(',')]
    phases = PHASES if args.phases == 'all' else args.phases.split(',')
    if args.skip_live:
        phases = [p for p in phases if p not in ('geocode', 'agent_live')]
    RESULTS.mkdir(parents=True, exist_ok=True)
    for phase in phases:
        log('=== phase', phase)
        if phase == 'report':
            sys.path.insert(0, str(BENCH))
            import report
            report.main()
        else:
            globals()['index_experiment' if phase == 'index' else phase](args)


if __name__ == '__main__':
    main()
