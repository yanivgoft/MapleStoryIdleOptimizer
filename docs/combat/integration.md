# API, calculator and release checks

## Reproduce a report locally

Follow [APP.md](../../APP.md) for installation. From the repository root start the API and browser in separate terminals.

```sh
.venv/bin/python -m uvicorn api.main:app --host 127.0.0.1 --port 9000
```

```sh
cd web && npm run dev
```

If the page loads but displays “Can't reach the calculator server”, check [API health](http://localhost:9000/api/health) and [classes](http://localhost:9000/api/classes). Verify the origin and `VITE_API_URL` in [api.ts](../../web/src/api.ts). Mock mode uses fixtures and cannot establish that the live engine works.

## Locate a mismatch

1. Record the class, level, content, stage, equipment, companion, timing mode and saved profile. Reproduce with the same request in [API docs](http://localhost:9000/api/docs).
2. For missing fields compare [schema](../../engine/common/schema.py), [form mapping](../../web/src/lib/schemaForm.ts), [input controls](../../web/src/components/InputsForm.tsx) and [API features](../../api/features.py). Verify that saving and reopening preserves explicit zero values.
3. If imported values differ, inspect the [workbook mapper](../../web/scripts/gen_xlsx_map.py) and [import tests](../../web/src/lib/importXlsx.test.ts). Check [equipment conversion](../../web/src/lib/equipment.ts) separately from the DPS formula.
4. For a timing mismatch compare [CastPlanner](../../web/src/components/CastPlanner.tsx) with the first differing API event. For a container-only failure check [Dockerfile](../../api/Dockerfile) and its [ignore rules](../../api/Dockerfile.dockerignore). Python reads shared tables from the web tree.

## Before publishing

Run `.venv/bin/python tests/run_all.py --build` from the root. This covers engine regressions, API tests, browser checks and production build. The runner's `--changed` option considers uncommitted changes only. Review [known gaps](../../KNOWN_GAPS.md) and compare one saved profile before and after. A passing build checks software behavior, while unverified combat timing still requires recordings.
