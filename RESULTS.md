# Test results

What happened when this example ran on a live Catalyst project.

## Setup

| | |
|---|---|
| Test date | 25 December 2026, about 09:30 to 09:50 IST |
| Catalyst environment | Development |
| Data centre | India |
| Functions | `rates_api` (Advanced I/O) and `fetch_rates` (Job), stack `python_3_13`, 256 MB for the job |
| Catalyst CLI | 1.27.2 |
| Source | The real files of the European Central Bank |

25 December is a TARGET holiday, so the newest rates were those of 24 December. This was one short session on one project. Treat the timings as observations, not as a guarantee.

For the measurements, the deployed copy of `fetch_rates` had extra log lines for time, memory and parameters. The rest of the code was the same as in this repo.

## Deploy

```sh
catalyst init --org YOUR_ORG_ID -p YOUR_PROJECT_ID -ni
catalyst deploy --only functions:rates_api,functions:fetch_rates --org YOUR_ORG_ID -p YOUR_PROJECT_ID -ni
```

```text
DEPLOYMENT SUCCESSFUL: rates_api
DEPLOYMENT SUCCESSFUL: fetch_rates
```

- A `catalyst-config.json` without `env_variables` was accepted.
- The CLI installed `requirements.txt` and sent the packages along. A small test function with one extra package could import it, from the folder of the function.
- Before the first job, `/convert` answered 503 `no_rates_yet`.

## The job

| Run | Log |
|---|---|
| First run, no parameters | `newest 2026-12-24, 64 added, 0 changed` |
| `from` = `1999-01-01` | `newest 2026-12-24, 7101 added, 1 changed`, 7.4 seconds, 91 MB at the peak |
| One day deleted and one rate changed by hand, then a normal run | `1 added, 1 changed`, 1.2 seconds, 51 MB at the peak |
| 61 days deleted, then three jobs submitted together | `61 added`, `0 added`, `0 added`. No day twice, no day missing |
| `from` = `2026-12-25`, a day without rates | `fetch_rates stopped: the file has no rates from 2026-12-25 on` |
| `from` = `bad`, one retry after 60 seconds | Failed, and started again 61 seconds later |
| Daily schedule at 05:18, time zone Europe/Berlin | Rates checked at 05:18:02 |

The 1 changed row of the second run is the oldest day of the 90-day file. The full file knows the day before it.

The three jobs did not insert at the same moment. That case was tested separately: 20 overlapping `insert_rows` calls with the same 5 days. One call stored all 5, and 19 got `DUPLICATE_VALUE`. With one duplicate among 5 rows, the call got `DUPLICATE_VALUE` and none of the 5 were stored.

## The rates and the conversions

Every row was read back and compared with a separately downloaded copy of the ECB file. The conversions were compared with a separate calculation with Python's `decimal`, to 4 decimals.

```text
ECB file days 7165 1999-01-04 2026-12-24
stored rows equal to the ECB file: 7165 of 7165
conversions equal to an independent calculation: 32
```

| Asked for | Rates used | `final` | Request | Result |
|---|---|---|---|---|
| Wednesday, 2026-12-23 | 2026-12-23 | true | 10378.72 INR to IDR | 2059613.5147 |
| Saturday, 2026-12-12 | 2026-12-11 | true | 93392.87 RON to JPY | 3045294.4206 |
| Sunday, 2026-12-13 | 2026-12-11 | true | 8319.70 IDR to TRY | 23.1653 |
| Good Friday, 2026-04-03 | 2026-04-02 | true | 48588.37 THB to GBP | 1122.6845 |
| Christmas, 2020-12-25 | 2020-12-24 | true | 93995.57 PLN to CNY | 166236.5791 |
| Today, a holiday, 2026-12-25 | 2026-12-24 | false | 30320.85 SGD to KRW | 31152742.0412 |

The other 26 were 1 May 2026 and 25 random dates since 1999.

## When something is wrong

| Case | Answer |
|---|---|
| The row of 11 December deleted, asked for 13 December | 503 `rates_missing` |
| Last good check set to 40 hours ago, then two failed jobs | 200 with the stored rates, `"hours_since_check": 40, "stale": true` |
| `amount=-1`, `amount=1e5`, `date=2026-02-30`, a date in 2030, `decimals=11`, a quote in `from` or `date` | 400 `bad_request` |
| `from=RUB` for 24 December 2026 | 404 `currency_not_published` |
| A date before 4 January 1999 | 404 `no_rates_for_date` |
| POST and DELETE | 405 |

5, 10 and 25 requests at once, three rounds each: all 120 were answered with 200. An answer usually took about 0.2 seconds, and 1.6 seconds after a pause.

## A refused request without its JSON

Later the same day, some answers to refused requests with a body came without their JSON, with the right status. It happened when the function answered without reading the body. Now `handler` always reads it first. 15 requests of each kind before the change, and two times 15 after it:

| Request with a body | Status | Without JSON before | After |
|---|---|---|---|
| `POST /convert`, small body | 405 | 5 of 15 | 0 of 30 |
| `POST /convert`, 8 KB | 405 | 13 of 15 | 0 of 30 |
| `PUT /rates` | 405 | 11 of 15 | 0 of 30 |
| `DELETE /rates` | 405 | 7 of 15 | 0 of 30 |
| `POST /other` | 404 | 4 of 15 | 0 of 30 |

`GET` requests with wrong values always had their JSON. For this check, `rates_api` was deployed under another name with the same code. `/status` still answered with the stored rates. The 88 local tests passed, and the three new ones fail without the change.

## Not tested live

- The ECB cannot be reached, or sends a broken file. The automated tests cover this with a fake ECB.
- Production environment and other data centres
- A pre-defined cron made in the console. The schedule was made through the API
- Several days in a row, and the change from one published day to the next
- Traffic above 25 requests at once
