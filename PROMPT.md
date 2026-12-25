# Setup prompt

Open this folder in your coding agent on a machine with the Catalyst CLI, and paste this:

```text
Set up this currency rates API in my own Catalyst by Zoho project. Read README.md and AGENTS.md first.

1. Check that I have Python 3.13 and the Catalyst CLI, and that I am logged in. If not, tell me what to run and wait.
2. Make a virtual environment, install requirements-dev.txt and run python -m pytest. Stop if a test fails.
3. Show me my Catalyst projects and ask which one to use. Do not pick one yourself.
4. Run catalyst init for that project. Keep the existing catalyst.json and functions folder.
5. Create the tables RateDays and RateStatus exactly as in README.md. If you cannot create tables, give me the steps for the console and wait. Check with me that rate_day and status_key are unique columns, because that cannot be changed later.
6. Show me what will be deployed and ask me before you run: catalyst deploy --only functions:rates_api,functions:fetch_rates
7. Give me the console steps for the job pool and for a cron that runs fetch_rates every day at 17:00 Europe/Berlin, with 3 retries. Wait until I am done.
8. Ask me to submit the job once. Then call /status and show me the newest rate date.
9. Convert 100 USD to EUR for last Sunday, and explain rate_date, exact_date and final to me.
10. Ask me how far back I need rates. If it is more than 90 days, tell me how to submit the job with the parameter `from`.
11. Read me the section "Using the ECB data" of README.md, and ask whether I plan to sell something with this data.
```
