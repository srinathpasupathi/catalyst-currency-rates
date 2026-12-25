# Currency rates API in Python on Catalyst by Zoho

A currency conversion API in Python on [Catalyst by Zoho](https://catalyst.zoho.com/): a daily job stores the euro reference rates of the European Central Bank (ECB), and an API converts amounts for any stored date.

I work on Catalyst at Zoho. This is my own example, not an official Zoho product.

**About Catalyst by Zoho:** it is an [agent-ready, full-stack cloud](https://catalyst.zoho.com/). One project brings front-end hosting, functions, app hosting, databases, file storage, sign-in, jobs, events and AI services. Coding agents can work with it through [agent skills](https://catalyst.zoho.com/catalyst-agent-skills.html), an [MCP server](https://docs.catalyst.zoho.com/en/ai-toolkit/catalyst-mcp-server/overview/) and a [CLI mode without prompts](https://docs.catalyst.zoho.com/en/ai-toolkit/ni-cli/motivation/).

What it does:

- Converts between all currencies the ECB publishes, for a date you choose.
- On weekends and holidays it uses the last published day, and the answer says which day that was.
- Calculates exactly and rounds once. There are no floats in the code.
- Keeps answering with the last good rates when the ECB cannot be reached, and shows how old they are.
- Tells a holiday apart from a day that it failed to store.

**The rates come from the [European Central Bank](https://www.ecb.europa.eu/stats/policy_and_exchange_rates/euro_reference_exchange_rates/html/index.en.html).** They are for information only, and the ECB strongly discourages using them for transactions. See [Using the ECB data](#using-the-ecb-data).

## Status

Run live on 25 December 2026 in the Development environment of one Catalyst project (India data centre), with the real ECB files. Commands and outputs are in [RESULTS.md](RESULTS.md).

- **Run live:** both functions, the daily job from a schedule, the full history import, and a retry after a failed job. All 7,165 stored days were equal to the ECB file, and 32 conversions were equal to a separate calculation, for weekdays, weekends and holidays. Also three overlapping jobs, a missing day, a changed rate, wrong input and 25 requests at once.
- **Fixed later the same day:** some answers to refused `POST`, `PUT` and `DELETE` requests came without their JSON. The new version of `rates_api` was run live again: 150 refused requests, all with JSON.
- **Only tested locally:** the ECB cannot be reached, or sends a broken, cut off or old file, and lost or refused Data Store calls. 88 automated tests on Python 3.13 cover these with the real Python SDK (1.6.0), a small fake Data Store and a fake ECB. Live, a job that failed for another reason left the stored rates in place, and the API kept answering with them.
- **Not tested:** the Production environment, other data centres, a pre-defined cron made in the console (the schedule was made through the API), and running for more than one day.

## How it fits together

```text
cron, once a day
  -> job function fetch_rates ----> ecb.europa.eu (last 90 days, XML)
       check the whole file
       add missing days             -> table RateDays
       remember the good check      -> table RateStatus

client -> Advanced I/O function rates_api -> reads both tables
```

| File | What it does |
|---|---|
| `functions/fetch_rates/ecb.py` | Download and check the file |
| `functions/fetch_rates/sync.py` | Decide which days to add or correct |
| `functions/fetch_rates/write_store.py` | All SDK calls of the job |
| `functions/rates_api/convert.py` | Choose the day, convert, round |
| `functions/rates_api/read_store.py` | All SDK calls of the API |

One row holds all rates of one day, so a day is stored completely or not at all. Each row also names the published day before it. If you ask for 25 December, and the row of 28 December says that the day before it was 24 December, the ECB published nothing in between. If the link does not fit, a day is missing here, and the API answers 503 instead of using an older rate without telling you.

## Quickest way

Clone this repo, open it in a coding agent, and paste the prompt from [PROMPT.md](PROMPT.md).

## Try it without Catalyst

You need Python 3.13.

```sh
python3.13 -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
python -m pytest
python test/run_local.py        # real ECB rates, kept in memory
curl "http://127.0.0.1:9000/convert?amount=100&from=USD&to=JPY"
```

## Set it up yourself

You also need a Catalyst project and the Catalyst CLI (`npm install -g zcatalyst-cli`, then `catalyst login`).

1. In the console, open **CloudScale > Data Store** and create two tables. Names are case-sensitive.

   `RateDays`

   | Column | Type | Settings |
   |---|---|---|
   | `rate_day` | Var Char, 10 | **Is Unique**, Is Mandatory |
   | `day_no` | Int | Is Mandatory. The same day as a number, 20261224 |
   | `prev_day` | Var Char, 10 | Is Mandatory. The published day before, or `none` |
   | `rates_json` | Text | Is Mandatory. The rates as strings, exactly as published |

   `RateStatus`

   | Column | Type | Settings |
   |---|---|---|
   | `status_key` | Var Char, 20 | **Is Unique**, Is Mandatory |
   | `last_ok_at` | BigInt | Is Mandatory. Epoch milliseconds |

   Set **Is Unique** when you create the column, because [it cannot be changed later](https://docs.catalyst.zoho.com/en/cloud-scale/help/data-store/columns/). Without it, two runs at the same time can store a day twice. Clear all permissions of the App User role on both tables: only the functions need them.

2. Link the folder and deploy. Check afterwards that the content of `catalyst.json` is unchanged. The CLI uses Python 3.13 on your machine to install `requirements.txt` during the deploy. The project ID is in the [General settings](https://docs.catalyst.zoho.com/en/getting-started/set-up-a-catalyst-project/general-settings/) of your project, and the org ID is part of the [console URL](https://docs.catalyst.zoho.com/en/getting-started/catalyst-organizations/).

   ```sh
   catalyst init --org YOUR_ORG_ID -p YOUR_PROJECT_ID -ni
   catalyst deploy --only functions:rates_api,functions:fetch_rates
   ```

3. In the console, open **Job Scheduling** and create a [job pool](https://docs.catalyst.zoho.com/en/job-scheduling/help/implementation/create-jobpool/) of type Function. Its memory [must be higher](https://docs.catalyst.zoho.com/en/job-scheduling/help/jobpool/key-concepts/) than the memory of `fetch_rates`.

4. Create a [pre-defined cron](https://docs.catalyst.zoho.com/en/job-scheduling/help/implementation/submit-job-predefined-cron/) that submits a job for `fetch_rates` to that pool **every day, also on weekends**, at 17:00 in the time zone Europe/Berlin. Set 3 retries with an interval of 1 hour. The ECB usually updates the rates at [around 16:00 CET](https://www.ecb.europa.eu/stats/policy_and_exchange_rates/euro_reference_exchange_rates/html/index.en.html) on working days.

5. Submit the job once by hand. It stores about 64 days. Then open `/status` of `rates_api`.

**Older rates.** Submit a job for `fetch_rates` with the parameter `from`, for example `from` = `2020-01-01`. It reads the full history file and stores every day from then on. Measured on 25 December 2026 in the Development environment, the whole history since 1999 was 7,165 rows and took 7.4 seconds with a peak of about 90 MB, in a function with 256 MB. If the job stops half way, submit it again: it continues with the missing days.

## API

The API is public and only reads. All numbers that matter are strings, so that no client turns them into floats by accident.

```sh
URL=YOUR_RATES_API_FUNCTION_URL     # no slash at the end

curl "$URL/convert?amount=49.99&from=GBP&to=EUR&date=2026-12-13"
curl "$URL/rates?date=2026-12-24"
curl "$URL/status"
```

```json
{
  "amount": "49.99", "from": "GBP", "to": "EUR", "result": "59.86",
  "rounding": "half up to 2 decimals, once, after an exact calculation",
  "date": "2026-12-13", "rate_date": "2026-12-11", "rate_age_days": 14,
  "exact_date": false, "final": true, "days_before": 2,
  "note": "The ECB published no rates for 2026-12-13 (weekend or holiday), so the last published day, 2026-12-11, was used.",
  "rates_per_euro": { "GBP": "0.83505", "EUR": "1" },
  "freshness": { "last_checked_at": "2026-12-25T03:50:55Z", "hours_since_check": 0, "stale": false },
  "source": { "name": "European Central Bank (ECB), euro foreign exchange reference rates", "...": "..." }
}
```

| Parameter | Rule |
|---|---|
| `amount` | Digits with an optional dot, not negative. Up to 15 digits before the dot and 10 after |
| `from`, `to` | Three-letter codes. `EUR` works too. `usd` is read as `USD` |
| `date` | Optional, `YYYY-MM-DD`, not after today in UTC. Without it, the newest stored day is used |
| `decimals` | Optional, 0 to 10. The default is 0 for ISK, JPY and KRW, and 2 for all others |

| Field | Meaning |
|---|---|
| `rate_date` | The day whose rates were used |
| `exact_date` | `false` if that is not the day you asked for. `note` then says why |
| `final` | `false` if the ECB may still publish rates for your date, for example today before 16:00. Do not store such an answer as settled |
| `rate_age_days` | Days from `rate_date` until today |
| `freshness.stale` | `true` if the ECB file was last read 30 hours ago or more, so at least one daily run failed |

| Status | Code | Meaning |
|---|---|---|
| 400 | `bad_request` | A parameter is wrong. `message` says which |
| 404 | `no_rates_for_date` | The date is before the first stored day |
| 404 | `currency_not_published` | The ECB has no rate for this currency on that day |
| 503 | `rates_missing` | Days around this date were never stored. Run the job with `from` |
| 503 | `no_rates_yet`, `unavailable` | The job has not run yet, or Data Store did not answer |

## How it calculates

`result = amount × rate of "to" ÷ rate of "from"`, both rates per euro, as published.

This is done with whole-number fractions (`fractions.Fraction`), so nothing is lost before the end. Then the result is rounded once, **half up**: 0.125 becomes 0.13. The rate between two non-euro currencies is never rounded on its own. That is why `rates_per_euro` shows the two published rates and not a rounded cross rate.

If your accounting rules want another rule, such as half to even, change `round_half_up` in `functions/rates_api/convert.py`. It is the only place that rounds.

## Using the ECB data

The [ECB's terms](https://www.ecb.europa.eu/services/using-our-site/disclaimer/html/index.en.html), read on 25 December 2026, allow free use of information from its site under conditions. Read them yourself before you publish something. In short:

- Show the figures accurately and name the ECB as the source. Every answer of this API has a `source` field for that. Show it to your users too.
- Say so if you changed the figures. Converted amounts and rates between two non-euro currencies are calculated here and are not ECB figures. The `source.changes` field says that.
- If you sell something that contains the data, tell buyers, before they pay and each time they use it, that the data is free on the ECB's website.

This project has no connection to the ECB. The MIT license covers the code, not the rates.

## Things that can catch you out

- **Do not use this to settle payments.** The ECB publishes reference rates for information. Your bank or card company uses other rates.
- **Today's rates come in the afternoon.** Until then you get the last published day with `final: false`.
- **A late publication waits for the next run.** If the ECB is later than your cron, the new day is stored one day later. A second cron in the evening closes that gap, and repeating the job does no harm.
- **`stale` is about the check, not the rate.** On a Sunday the rate is two days old and fine. `stale` means that the job could not read the ECB file.
- **Corrections are taken over.** If the ECB changes a rate of the last 90 days, the next run replaces the stored one, and the same request then gives another result. If you need to prove a conversion later, store the whole answer.
- **After more than 90 days without a good run** there is a hole that the daily job cannot fill. The API answers 503 for those dates until you run the job with `from`.
- **Currencies come and go.** The rouble, for example, has had no ECB rate [since March 2022](https://www.ecb.europa.eu/stats/policy_and_exchange_rates/euro_reference_exchange_rates/html/index.en.html). You get a 404 for later dates, not an old rate.
- **Anyone who knows the address can call the API**, and every call reads Data Store two to three times. If that matters, put [API Gateway throttling](https://docs.catalyst.zoho.com/en/cloud-scale/help/api-gateway/key-concepts/) in front.
- **In the Python SDK, pass the request as `req=`.** The first argument of `initialize()` is an app name.
- **Pin the SDK.** On Python 3.9, `pip install zcatalyst-sdk` without a version can install an older release with no error.

## When not to use this

- You need rates during the day, buying and selling rates, or crypto. The ECB publishes one rate per working day.
- You need a currency that the ECB does not publish. There are 29 besides the euro at the moment.

## Limits

Limits of Catalyst itself that this repo mentions are defaults or what one test project showed, not fixed ceilings. Catalyst support can raise soft limits on request: write to support@zohocatalyst.com with your project, the limit and the number you need. See [Catalyst limits and how to raise them](https://github.com/srinathpasupathi/catalyst-examples/blob/main/limits.md).

## Related examples

- [catalyst-csv-import-python](https://github.com/srinathpasupathi/catalyst-csv-import-python): import a large CSV file and resume if time runs out
- [catalyst-cron-heartbeat](https://github.com/srinathpasupathi/catalyst-cron-heartbeat): get an alert when a scheduled job did not run
- [catalyst-feed-digest](https://github.com/srinathpasupathi/catalyst-feed-digest): read RSS and Atom feeds and make one digest a day
- [catalyst-page-analytics](https://github.com/srinathpasupathi/catalyst-page-analytics): count page views on a small website without storing who came

All examples, sorted by what you want to build: [catalyst-examples](https://github.com/srinathpasupathi/catalyst-examples).

## License

MIT, for the code.
