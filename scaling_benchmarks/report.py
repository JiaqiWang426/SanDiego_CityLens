"""Aggregate raw benchmark runs into CSV summaries, budget compliance and figures.

Reads scaling_benchmarks/results/raw/*.jsonl (written by run_benchmarks.py); never re-runs
experiments. Warm-up runs are excluded from every statistic.
"""
from __future__ import annotations

import csv
import json
import math
from collections import defaultdict
from pathlib import Path

import numpy as np

BENCH = Path(__file__).resolve().parent
RESULTS = BENCH / 'results'
RAW = RESULTS / 'raw'
FIGURES = BENCH / 'figures'
TIER_ORDER = ['n1000', 'n10000', 'n50000', 'n100000', 'full']

# Validated categorical slots (light mode), fixed order; gray for context series.
BLUE, ORANGE, AQUA, YELLOW, MAGENTA = '#257de0', '#f47230', '#00b894', '#f2a600', '#ee7fac'
SERIES = [BLUE, ORANGE, AQUA, YELLOW]
MARKERS = ['o', 's', '^', 'D']
GRAY, TEXT, TEXT2, GRID = '#9a9a9a', '#191919', '#666666', '#e6e6e6'


def read(name):
    path = RAW / f'{name}.jsonl'
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]


def stats(values):
    arr = np.array([v for v in values if v is not None and not (isinstance(v, float) and math.isnan(v))], dtype=float)
    if not len(arr):
        return None
    return dict(n=len(arr), median=float(np.median(arr)), p95=float(np.percentile(arr, 95)), min=float(arr.min()),
                max=float(arr.max()), std=float(arr.std(ddof=1)) if len(arr) > 1 else 0.0)


def med(values):
    vals = [v for v in values if v is not None]
    return float(np.median(vals)) if vals else None


# --------------------------------------------------------------------------- tables
def sizes(build):
    out = {}
    for r in build:
        if 'sr_records' in r:
            out[r['tier']] = dict(sr=r['sr_records'], col=r['collision_records'])
    return out


def scaling_rows():
    build, inter, index = read('build'), read('interactive'), read('index')
    mock, geo, live = read('agent_mock'), read('geocode'), read('agent_live')
    size = sizes(build)
    rows = []

    def add(operation, scenario, tier, values, dataset='service_requests', unit='ms', kind='measured', **extra):
        s = stats(values)
        if not s:
            return
        sz = size.get(tier, {})
        records = sz.get('col') if dataset == 'traffic_collisions' else sz.get('sr')
        rows.append(dict(operation=operation, scenario=scenario, dataset=dataset, tier=tier,
                         dataset_records=records, service_requests=sz.get('sr'), collisions=sz.get('col'),
                         runs=s['n'], median_ms=round(s['median'], 2), p95_ms=round(s['p95'], 2),
                         min_ms=round(s['min'], 2), max_ms=round(s['max'], 2), std_ms=round(s['std'], 2),
                         measurement=kind, **extra))

    by = defaultdict(list)
    for r in build:
        if 'total_ms' in r and not r['warmup']:
            by[r['tier']].append(r)
    for tier, runs in by.items():
        add('database_construction', 'fresh_db_init_load_both_datasets', tier, [r['total_ms'] for r in runs], dataset='both')
        add('cleaning_classification', 'parse_validate_stage+sql_classification', tier, [r['cleaning_classification_ms'] for r in runs])
        for phase in ('init_ms', 'staging_validation_ms', 'upsert_ms', 'classification_ms', 'analyze_ms',
                      'collision_load_ms', 'reader_setup_ms'):
            add('build_phase', phase[:-3], tier, [r[phase] for r in runs],
                dataset='traffic_collisions' if phase == 'collision_load_ms' else 'service_requests')
    for r in build:
        if r.get('step') == 'restore_stored_geocodes':
            add('harness_step', 'restore_stored_collision_geocodes', r['tier'], [r['ms']], dataset='traffic_collisions',
                kind='single run (harness, not production)', updated_rows=r['updated'])

    groups = defaultdict(list)
    for r in inter:
        if not r['warmup']:
            groups[(r['operation'], r['scenario'], r['tier'])].append(r)
    for (op, sc, tier), runs in groups.items():
        dataset = 'traffic_collisions' if 'collision' in sc else 'service_requests'
        if op == 'dashboard_refresh_concurrent':
            dataset = 'service_requests'
        extra = dict(median_response_bytes=med([r.get('bytes') for r in runs]))
        if op == 'map_viewport':
            extra.update(median_total_in_view=med([r['total'] for r in runs]), median_items=med([r['items'] for r in runs]),
                         modes='/'.join(sorted({r['mode'] for r in runs})))
        if op in ('dashboard_filtering', 'statistical_aggregation'):
            extra.update(median_items=med([r.get('items') for r in runs]), median_total=med([r.get('total') for r in runs]))
        if op == 'postgis_spatial':
            extra.update(median_items=med([r.get('rows') for r in runs]))
        add(op, sc, tier, [r['ms'] for r in runs], dataset=dataset, **extra)

    groups = defaultdict(list)
    for r in index:
        if not r['warmup']:
            groups[(r['query'], r['variant'], r['tier'])].append(r['ms'])
    for (q, variant, tier), values in groups.items():
        add('spatial_index_ab', f'{q}:{variant}', tier, values,
            dataset='traffic_collisions' if 'collision' in q else 'service_requests', kind='admin transaction, rolled back')

    groups = defaultdict(list)
    for r in mock:
        if not r['warmup']:
            groups[(r['case'], r['tier'])].append(r)
    for (case, tier), runs in groups.items():
        add('agent_mocked_llm', case, tier, [r['ms'] for r in runs], dataset='both', kind='mocked LLM, real SQL',
            median_db_tool_ms=round(med([r['db_tool_ms'] for r in runs]), 2),
            median_tool_result_rows=med([r['tool_result_rows'] for r in runs]),
            median_tool_result_bytes=med([r['tool_result_bytes'] for r in runs]),
            median_compose_input_bytes=med([r['compose_input_bytes'] for r in runs]),
            median_plan_input_bytes=med([r['plan_input_bytes'] for r in runs]),
            median_response_bytes=med([r['response_bytes'] for r in runs]))

    measured = [r for r in geo if not r['warmup']]
    if measured:
        add('geocoding', 'user_location_resolver_census', 'n/a', [r['ms'] for r in measured], dataset='external',
            kind=f'live ({len(measured)} calls)',
            statuses=';'.join(f'{k}={v}' for k, v in sorted(_count(r['status'] for r in measured).items())))
    measured = [r for r in live if not r.get('warmup', True) and 'ms' in r]
    if measured:
        tier = measured[0].get('tier', 'full')
        add('agent_e2e', 'chat_address_conditional', tier, [r['ms'] for r in measured], dataset='both',
            kind=f'live ({len(measured)} turns)',
            statuses=';'.join(f'{k}={v}' for k, v in sorted(_count(r['status'] for r in measured).items())))
        for comp in ('llm_interpretation_ms', 'llm_planning_ms', 'geocoding_ms', 'db_tools_ms', 'llm_composition_ms', 'llm_other_ms'):
            values = [r.get(comp, 0.0) for r in measured]
            if any(values):
                add('agent_e2e_component', comp[:-3], tier, values, dataset='both', kind='live')
        add('agent_e2e_component', 'other_orchestration', tier,
            [max(0.0, r['ms'] - sum(r.get(c, 0.0) for c in ('llm_interpretation_ms', 'llm_planning_ms', 'geocoding_ms',
                                                           'db_tools_ms', 'llm_composition_ms', 'llm_other_ms')))
             for r in measured], dataset='both', kind='live (residual)')
    return rows


def _count(items):
    out = defaultdict(int)
    for i in items:
        out[i] += 1
    return out


def write_csv(path, rows):
    keys = list(dict.fromkeys(k for r in rows for k in r))
    with path.open('w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader(); w.writerows(rows)


# Evidence-based explanations, written after inspecting results/plans and the
# component timings (see criterion/SCALING.md section 6). Keyed by budget id.
EXPLANATIONS = {
    'cleaning_classification': 'Linear in records (0.22 s at 1k to 18.7 s at 303k). Largest part is the set-based SQL '
                               'classification backfill (14.1 s), which updates every new row once.',
    'database_construction': 'Linear in records; 30.2 s for 303,225 requests + 78,494 collisions. Classification backfill '
                             '(14.1 s) and upsert with GiST/B-tree index maintenance (6.0 s) dominate.',
    'dashboard_filtering': 'Grows with the 31,667-record 2026/District 1 scope (count + ORDER BY over the scope); '
                           '~25 ms per request is fixed connection + reader-role check.',
    'statistical_aggregation': 'Six grouped passes over the 2026 scope per /summary; grows ~2x from 100k to 303k but '
                               'stays 2.7x under budget.',
    'postgis_spatial': 'Spatial SQL itself is 32 ms (GiST bitmap scan), but every DatabaseTools.execute also runs '
                       'get_dataset_metadata, which makes two full sequential scans of service_requests (438 ms at '
                       '303k, linear in table size). Metadata, not the radius query, breaks the budget.',
    'map_viewport': 'Server-side grid clustering above 700 records bounds the payload (<=389 bubbles, <=23 KB); latency '
                    'follows the in-view record count, not rendered marker count.',
    'geocoding': 'Live US Census API; independent of database size. 28/36 resolved by Census; 8 fell back to SanGIS (3 resolved, 1 '
                 'needs confirmation, 2 no match, 2 out of scope). Fallback calls are included and stay < 0.75 s.',
    'agent_e2e': '28/30 turns completed (2 plan rejections by the Agent validator, included). LLM calls are ~80% of '
                 'time (interpretation 2.7 s + composition 1.5 s median); DB tools 0.4 s median.',
}


def compliance(rows):
    budget = json.loads((BENCH / 'performance_budget.json').read_text())
    out = []
    for b in budget['budgets']:
        op = {'cleaning_classification': 'cleaning_classification', 'database_construction': 'database_construction',
              'dashboard_filtering': 'dashboard_filtering', 'statistical_aggregation': 'statistical_aggregation',
              'postgis_spatial': 'postgis_spatial', 'map_viewport': 'map_viewport', 'geocoding': 'geocoding',
              'agent_e2e': 'agent_e2e'}[b['id']]
        candidates = [r for r in rows if r['operation'] == op and r['tier'] in ('full', 'n/a')]
        if not candidates:
            out.append(dict(operation=b['operation'], dataset_size='-', budget_ms=b['budget_ms'], median_ms='', p95_ms='',
                            criterion='', status='NOT MEASURED', worst_scenario='', explanation='No measurement available.'))
            continue
        crit = 'p95' if b['kind'] == 'interactive' else 'median'
        worst = max(candidates, key=lambda r: r[f'{crit}_ms'])
        passed = all(r[f'{crit}_ms'] <= b['budget_ms'] for r in candidates)
        if worst['tier'] == 'n/a':
            size = 'n/a (external service)'
        elif op == 'database_construction':
            size = f"{worst['service_requests']:,} SR + {worst['collisions']:,} collisions"
        else:
            size = f"{worst['dataset_records']:,} {'collisions' if worst['dataset'] == 'traffic_collisions' else 'SR'}" \
                if isinstance(worst['dataset_records'], int) else f"{worst['service_requests']:,} SR + {worst['collisions']:,} collisions"
        detail = f"worst of {len(candidates)} scenario(s): {worst['scenario']}"
        out.append(dict(operation=b['operation'], dataset_size=size, budget_ms=b['budget_ms'], median_ms=worst['median_ms'],
                        p95_ms=worst['p95_ms'], criterion=f'{crit} <= budget', status='PASS' if passed else 'FAIL',
                        worst_scenario=worst['scenario'], scenarios=len(candidates),
                        explanation=EXPLANATIONS.get(b['id'], detail)))
    return out


# --------------------------------------------------------------------------- figures
def style(ax, title=None):
    ax.set_facecolor('white')
    for side in ('top', 'right'):
        ax.spines[side].set_visible(False)
    for side in ('left', 'bottom'):
        ax.spines[side].set_color('#bdbdbd')
    ax.tick_params(colors=TEXT2, labelsize=8)
    ax.grid(True, color=GRID, linewidth=.6)
    ax.set_axisbelow(True)
    if title:
        ax.set_title(title, loc='left', fontsize=10, color=TEXT, fontweight='bold')


def plain_log(ax, axis='y'):
    from matplotlib.ticker import FuncFormatter, LogLocator, NullFormatter
    a = ax.yaxis if axis == 'y' else ax.xaxis
    a.set_major_locator(LogLocator(base=10, subs=(1, 2, 5)))
    a.set_major_formatter(FuncFormatter(lambda v, _: f'{v:,.0f}' if v >= 1 else f'{v:g}'))
    a.set_minor_formatter(NullFormatter())


def budget_line(ax, value, label):
    ax.axhline(value, color='#444444', linestyle=(0, (4, 3)), linewidth=1.1)
    ax.annotate(label, xy=(1, value), xycoords=('axes fraction', 'data'), xytext=(-2, 3), textcoords='offset points',
                ha='right', va='bottom', fontsize=7.5, color='#444444')


def tier_ticks(size):
    labels = []
    for t in TIER_ORDER:
        if t in size:
            sr, col = size[t]['sr'], size[t]['col']
            labels.append(f"{sr/1000:,.0f}k SR\n{col/1000:,.1f}k coll." if col < 10000 else f"{sr/1000:,.0f}k SR\n{col/1000:,.0f}k coll.")
    return labels


def fig_preprocessing(rows, size):
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.8), gridspec_kw=dict(width_ratios=[1.15, 1]))
    ax = axes[0]
    for i, (op, label) in enumerate([('database_construction', 'Database construction (both datasets)'),
                                     ('cleaning_classification', 'Cleaning + classification (service requests)')]):
        pts = sorted([r for r in rows if r['operation'] == op], key=lambda r: r['service_requests'])
        x = [r['service_requests'] for r in pts]
        y = [r['median_ms'] / 1000 for r in pts]
        lo = [(r['median_ms'] - r['min_ms']) / 1000 for r in pts]
        hi = [(r['max_ms'] - r['median_ms']) / 1000 for r in pts]
        ax.errorbar(x, y, yerr=[lo, hi], color=SERIES[i], marker=MARKERS[i], markersize=6, linewidth=2, capsize=3, label=label)
        ax.annotate(f'{y[-1]:.1f} s', (x[-1], y[-1]), xytext=(6, 0), textcoords='offset points', fontsize=8, color=TEXT, va='center')
    ax.set_xscale('log'); ax.set_yscale('log'); plain_log(ax); ax.set_ylim(0.1, 400)
    budget_line(ax, 120, 'construction budget 120 s')
    budget_line(ax, 60, 'cleaning + classification budget 60 s')
    ax.set_xlabel('Get It Done service requests loaded (log)', fontsize=8.5, color=TEXT2)
    ax.set_ylabel('Median wall time, s (log; bars = min-max of 5 runs)', fontsize=8.5, color=TEXT2)
    style(ax, 'Offline processing scales ~linearly with records')
    ax.legend(fontsize=7.5, frameon=False, loc='lower right')
    ax = axes[1]
    phases = [('staging_validation', 'CSV parse + validate + stage', BLUE), ('upsert', 'Upsert + GiST/B-tree index maintenance', ORANGE),
              ('classification', 'SQL classification backfill', AQUA), ('collision_load', 'Collision import', YELLOW),
              ('init', 'Schema/tool init', MAGENTA)]
    tiers = [t for t in TIER_ORDER if t in size]
    lefts = np.zeros(len(tiers))
    for key, label, color in phases:
        vals = np.array([next((r['median_ms'] for r in rows if r['operation'] == 'build_phase' and r['scenario'] == key
                               and r['tier'] == t), 0) / 1000 for t in tiers])
        ax.barh(range(len(tiers)), vals, left=lefts, color=color, edgecolor='white', linewidth=1.5, label=label, height=.62)
        lefts += vals
    ax.set_yticks(range(len(tiers)), tier_ticks(size), fontsize=7.5)
    ax.invert_yaxis()
    ax.set_xlabel('Median seconds per phase (linear)', fontsize=8.5, color=TEXT2)
    style(ax, 'Where construction time goes')
    ax.grid(axis='y', visible=False)
    ax.legend(fontsize=7, frameon=False, loc='lower center', bbox_to_anchor=(0.5, -0.42), ncol=2)
    fig.tight_layout()
    fig.savefig(FIGURES / 'preprocessing_scaling.png', dpi=160, facecolor='white')
    plt.close(fig)


def fig_queries(rows, size):
    import matplotlib.pyplot as plt
    budget = {b['id']: b['budget_ms'] for b in json.loads((BENCH / 'performance_budget.json').read_text())['budgets']}
    panels = [('dashboard_filtering', 'Dashboard filtering (/requests)', budget['dashboard_filtering']),
              ('statistical_aggregation', 'Statistical aggregation (/summary, /comparisons)', budget['statistical_aggregation']),
              ('postgis_spatial', 'PostGIS spatial Agent tools (800 m)', budget['postgis_spatial']),
              ('map_viewport', 'Map viewport + clustering (/map)', budget['map_viewport'])]
    tiers = [t for t in TIER_ORDER if t in size]
    fig, axes = plt.subplots(2, 2, figsize=(11.5, 7.6), sharex=True)
    for ax, (op, title, b) in zip(axes.flat, panels):
        scenarios = list(dict.fromkeys(r['scenario'] for r in rows if r['operation'] == op))
        colored = [s for s in scenarios if 'collision' not in s][:4]
        for s in scenarios:
            pts = {r['tier']: r for r in rows if r['operation'] == op and r['scenario'] == s}
            xs = [i for i, t in enumerate(tiers) if t in pts]
            ys = [pts[tiers[i]]['p95_ms'] for i in xs]
            if s in colored:
                k = colored.index(s)
                ax.plot(xs, ys, color=SERIES[k], marker=MARKERS[k], markersize=5, linewidth=2, label=s)
            else:
                ax.plot(xs, ys, color=GRAY, marker='x', markersize=5, linewidth=1.2, linestyle='--', label=s + ' (collisions)')
        budget_line(ax, b, f'budget {b:,} ms (P95)')
        ax.set_yscale('log'); ax.set_ylim(40, b * 3.2); plain_log(ax)
        ax.set_ylabel('P95 latency, ms (log)', fontsize=8.5, color=TEXT2)
        style(ax, title)
        ax.legend(fontsize=6.8, frameon=False, loc='upper left', ncol=2)
    for ax in axes[1]:
        ax.set_xticks(range(len(tiers)), tier_ticks(size), fontsize=7.5)
    fig.suptitle('Interactive operations: P95 of 30 measured runs vs dataset size (5 warm-ups excluded)',
                 x=0.01, ha='left', fontsize=10.5, color=TEXT)
    fig.tight_layout()
    fig.savefig(FIGURES / 'query_scaling.png', dpi=160, facecolor='white')
    plt.close(fig)


def fig_agent(rows, size):
    import matplotlib.pyplot as plt
    live = [r for r in read('agent_live') if not r.get('warmup', True) and 'ms' in r]
    fig, axes = plt.subplots(1, 3, figsize=(13, 5.0), gridspec_kw=dict(width_ratios=[1.5, 1, 1]))
    ax = axes[0]
    comps = [('llm_interpretation_ms', 'LLM interpretation', BLUE), ('geocoding_ms', 'Geocoding (Census)', ORANGE),
             ('db_tools_ms', 'DB + tool execution', AQUA), ('llm_composition_ms', 'LLM final response', YELLOW),
             ('other', 'Other orchestration', GRAY)]
    questions = sorted({r['question'] for r in live})
    labels = ['Q1 request count', 'Q2 collision count', 'Q3 monthly collisions', 'Q4 compare 2 addresses', 'Q5 pothole filter']
    left = np.zeros(len(questions))
    for key, label, color in comps:
        vals = []
        for q in questions:
            runs = [r for r in live if r['question'] == q]
            if key == 'other':
                vals.append(np.median([max(0, r['ms'] - sum(r.get(c, 0) for c in ('llm_interpretation_ms', 'llm_planning_ms', 'geocoding_ms',
                                       'db_tools_ms', 'llm_composition_ms', 'llm_other_ms'))) for r in runs]) / 1000)
            else:
                vals.append(np.median([r.get(key, 0) + (r.get('llm_planning_ms', 0) + r.get('llm_other_ms', 0) if key == 'llm_interpretation_ms' else 0)
                                       for r in runs]) / 1000)
        ax.barh(range(len(questions)), vals, left=left, color=color, edgecolor='white', linewidth=1.5, height=.62, label=label)
        left += np.array(vals)
    for i, q in enumerate(questions):
        runs = [r['ms'] / 1000 for r in live if r['question'] == q]
        ax.plot(np.percentile(runs, 95), i, marker='|', markersize=14, color=TEXT, markeredgewidth=2)
    ax.axvline(10, color='#444444', linestyle=(0, (4, 3)), linewidth=1.1)
    ax.annotate('budget 10 s (P95)', xy=(10, 1), xycoords=('data', 'axes fraction'), xytext=(3, -10),
                textcoords='offset points', fontsize=7.5, color='#444444', va='top')
    ax.set_yticks(range(len(questions)), [labels[q] for q in questions], fontsize=7.5)
    ax.invert_yaxis()
    ax.set_xlabel('Seconds (bars = median component time; | = P95 end-to-end)', fontsize=8, color=TEXT2)
    style(ax, f'Live Agent turn breakdown ({len(live)} turns, full data)')
    ax.grid(axis='y', visible=False)
    ax.legend(fontsize=7, frameon=False, loc='upper center', bbox_to_anchor=(0.45, -0.17), ncol=3)
    tiers = [t for t in TIER_ORDER if t in size]
    cases = list(dict.fromkeys(r['scenario'] for r in rows if r['operation'] == 'agent_mocked_llm'))
    for ax, key, title, ylabel in [(axes[1], 'median_compose_input_bytes', 'Data sent to LLM vs dataset size', 'Composer input, bytes'),
                                   (axes[2], 'median_db_tool_ms', 'DB tool time vs dataset size', 'Median DB tool time, ms')]:
        for k, case in enumerate(cases[:4]):
            pts = {r['tier']: r for r in rows if r['operation'] == 'agent_mocked_llm' and r['scenario'] == case}
            xs = [i for i, t in enumerate(tiers) if t in pts]
            ax.plot(xs, [pts[tiers[i]][key] for i in xs], color=SERIES[k], marker=MARKERS[k], markersize=5, linewidth=2, label=case)
        ax.set_xticks(range(len(tiers)), [{'n1000': '1k', 'n10000': '10k', 'n50000': '50k', 'n100000': '100k', 'full': '303k'}[t] for t in tiers], fontsize=7.5)
        ax.set_xlabel('Service-request tier (mocked LLM, real SQL)', fontsize=8, color=TEXT2)
        ax.set_ylabel(ylabel, fontsize=8, color=TEXT2)
        ax.set_ylim(bottom=0)
        style(ax, title)
    axes[1].legend(fontsize=7, frameon=False, loc='upper left')
    fig.tight_layout()
    fig.savefig(FIGURES / 'agent_latency_breakdown.png', dpi=160, facecolor='white')
    plt.close(fig)


def fig_index(rows, size):
    import matplotlib.pyplot as plt
    tiers = [t for t in TIER_ORDER if t in size]
    fig, axes = plt.subplots(1, 2, figsize=(11, 3.9), sharey=False)
    for ax, (q, title) in zip(axes, [('service_requests_800m', 'Service requests: count within 800 m (all years)'),
                                     ('traffic_collisions_800m', 'Collisions: monthly aggregate within 800 m (all years)')]):
        for k, variant in enumerate(['with_gist_index', 'without_gist_index']):
            pts = {r['tier']: r for r in rows if r['operation'] == 'spatial_index_ab' and r['scenario'] == f'{q}:{variant}'}
            xs = [i for i, t in enumerate(tiers) if t in pts]
            ax.plot(xs, [pts[tiers[i]]['median_ms'] for i in xs], color=SERIES[k], marker=MARKERS[k], markersize=5,
                    linewidth=2, label=variant.replace('_', ' '))
            ax.annotate(f"{pts[tiers[xs[-1]]]['median_ms']:.1f} ms", (xs[-1], pts[tiers[xs[-1]]]['median_ms']),
                        xytext=(-8, 7 if k == 0 else -13), textcoords='offset points', ha='right', fontsize=8, color=TEXT)
        ax.set_yscale('log'); plain_log(ax)
        ax.set_xticks(range(len(tiers)), tier_ticks(size), fontsize=7.5)
        ax.set_ylabel('Median SQL time, ms (log)', fontsize=8.5, color=TEXT2)
        style(ax, title)
        ax.legend(fontsize=7.5, frameon=False, loc='upper left')
    fig.tight_layout()
    fig.savefig(FIGURES / 'spatial_index_comparison.png', dpi=160, facecolor='white')
    plt.close(fig)


def main():
    FIGURES.mkdir(parents=True, exist_ok=True)
    rows = scaling_rows()
    write_csv(RESULTS / 'scaling_results.csv', rows)
    comp = compliance(rows)
    write_csv(RESULTS / 'budget_compliance.csv', comp)
    size = sizes(read('build'))
    import matplotlib
    matplotlib.use('Agg')
    matplotlib.rcParams.update({'font.family': 'DejaVu Sans', 'axes.titlepad': 8})
    fig_preprocessing(rows, size)
    fig_queries(rows, size)
    if read('agent_live'):
        fig_agent(rows, size)
    fig_index(rows, size)
    for r in comp:
        print(f"{r['status']:12} {r['operation']:40} median {r['median_ms']} p95 {r['p95_ms']} budget {r['budget_ms']}  [{r['worst_scenario']}]")


if __name__ == '__main__':
    main()
