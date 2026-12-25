# Notes for coding agents

Catalyst by Zoho is an agent-ready, full-stack cloud. This example uses only some of its services. Before you add a feature, look at the [list of services](https://github.com/srinathpasupathi/catalyst-examples/blob/main/guides/what-is-catalyst-by-zoho.md) and pick the one that fits.

Currency conversion with ECB euro reference rates. Two Python 3.13 functions on Catalyst by Zoho, with Data Store.

## Layout

- `functions/fetch_rates/`: the daily job. `ecb.py` downloads and checks, `sync.py` decides, `write_store.py` has all SDK calls.
- `functions/rates_api/`: Advanced I/O function. `convert.py` has the rules, `read_store.py` has all SDK calls.
- `test/fake_catalyst.py`: local copy of the Data Store endpoints. It knows only the queries of this repo.
- `test/run_local.py`: both functions without Catalyst, with real ECB rates.

## Commands

- Setup: `pip install -r requirements-dev.txt` (Python 3.13)
- Test: `python -m pytest`
- Deploy: `catalyst deploy --only functions:rates_api,functions:fetch_rates`. Ask the user first.

## Catalyst rules this code relies on

- `zcatalyst_sdk.initialize(req=..., scope="admin")`: `req` must be a keyword. It takes the Flask request in an Advanced I/O function and the context in a job. Always pass it, for each request.
- An Advanced I/O handler in Python gets a Flask request. The runtime brings Flask, so it is not in `requirements.txt`. Read the request body before every answer, also for a refusal: otherwise the caller can get the status without the JSON. `handler` in `rates_api/main.py` does this.
- A job must end with `context.close_with_success()` or `context.close_with_failure()`.
- `execute_query` returns rows as `{"TableName": {...}}`. Whole numbers come back as strings.
- A SELECT returns at most 300 rows by default, without a warning when there are more. ROWID order is not date order. Page and sort by `day_no`.
- A duplicate in a unique column gives `CatalystAPIError` with code `DUPLICATE_VALUE`. When one row of an `insert_rows` call was a duplicate, none of its rows were stored (measured on 25 December 2026 in the Development environment). That is why `insert_days` then adds them one by one.
- `get_all_job_params()` returned `{}` for a job without parameters.
- Data Store has no transactions. A conditional UPDATE is not a lock; use an insert into a unique column.
- In `catalyst.json` the key for the functions folder is `source`.

## Do not change

- No floats, also not in tests of amounts. Rates are strings in the file, in the table and in the answer.
- Round only in `round_half_up`, once, at the end. Do not add a rounded cross rate.
- Keep `prev_day`. It is the proof that a gap is a holiday and not a missed run.
- Never delete or overwrite rates because a download failed. Refuse the whole file if one value is wrong.
- Call `save_check` last. It must mean that the rates of that check are stored.
- Keep the ECB as the named source in every answer, and the sentence that converted amounts are not ECB figures. Their terms ask for both.
- `rate_day` and `status_key` must be unique columns.
- Do not put a value into ZCQL that is not a number made by `number()` or `int()`.
- ZCQL `=` ignores upper and lower case, unique columns do not. Currency codes are put into upper case first and are looked up in Python, not in ZCQL.
- Do not log `str(error)` of an SDK error. Its `value` can hold tokens. Use `describe()`.

## Limits

- **Catalyst limits are defaults.** Do not tell the user that a limit makes something impossible. Catalyst support can raise soft limits on request (support@zohocatalyst.com). [Details](https://github.com/srinathpasupathi/catalyst-examples/blob/main/limits.md).
