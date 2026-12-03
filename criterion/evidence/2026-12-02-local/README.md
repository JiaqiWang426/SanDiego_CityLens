# December 2 local regression evidence

Base commit: f1e99cb (local main before remote synchronization could be confirmed).
The worktree included user edits in explorer_api.py, explorer_store.py, test_explorer_api.py, explorer.html, explorer.js and investigation.css. These results identify a development worktree, not an immutable submission artifact. Tests ran locally on macOS, using the existing virtual environment. No live-model evaluation or production data mutation was performed.

Commands from repository root:

```sh
.venv/bin/python -m pytest backend/agent_tests backend/explorer_tests -q --disable-warnings
node --test frontend/tests/*.test.cjs
```

- Python: 648 passed, 68 skipped, 13.00 seconds. [Log](pytest.txt).
- Node: 3 test files passed, zero failures. [Log](node.txt). The TAP file count is not a count of all scenarios within those files.
- Focused preflight: 46 passed, 6 skipped for test_explorer_api.py and test_classification.py; this overlaps the full suite and must not be added to it.

CI, isolated database/browser checks skipped by the default environment, final-snapshot browser replay, live-model acceptance remain separate verification tasks. After this test run, main was fast-forwarded to 72f21e3. The four upstream commits change documentation and add scaling_benchmarks; they do not modify the tested backend/frontend files. Raw scaling evidence is now available and was recomputed locally without rerunning external experiments.

## Additional evidence after synchronization

- [M2 CSV replay](m2-csv-replay.json): recomputed March parking 861, January park graffiti 17, LA JOLLA subset 5 from the source CSV using the independent pandas classifier. Source SHA-256 is recorded. This does not exercise the live API or browser.
- [Benchmark verification](benchmark-verification.json): regenerated 212 summary rows from archived raw JSONL and checked all 8 budget rows against the committed summary. Median, P95, budget and pass/fail agree; 7 pass and 1 fails. No paid API or database benchmark rerun occurred.
- Corrected the benchmark harness directory resolution after its rename from benchmarks to scaling_benchmarks. CLI help and offline aggregation execute successfully.

## Final local browser replay

The same development worktree was tested with installed Google Chrome through Playwright on December 2. The three browser tests passed, including dashboard filters, stale-response protection, explicit analysis area, map panning and the Agent map-view bridge. The full Agent/Explorer run with browser enabled recorded **651 passed, 67 skipped** in 19.32 seconds; see [log](pytest-with-browser.txt). This run uses a deterministic BrowserStore and fake model. It verifies frontend interaction, not the M2 861/17/5 values against a live database. Docker-gated database checks remain among the skips.
