# Deployment

Render builds the `Dockerfile` and runs it. Each environment has its own Render service and its own Neon database.

|            | Service                | Deployed                                                    |
| ---------- | ---------------------- | ----------------------------------------------------------- |
| Staging    | `twiggy-genie-staging` | By `deploy_staging.yml`, after CI passes on `dev`           |
| Production | `twiggy-genie`         | By hand: **Actions → Release to production → Run workflow** |

Every start creates or updates the tables and loads the dataset. If that fails, Render keeps the previous version running.
After each deploy, `scripts/smoke_test.py` orders a dish through the live `/mcp` and cancels it. If that fails in
production, the workflow deploys the previous commit again.

## 1. Neon

Create two projects, `twiggy-staging` and `twiggy-production`, both with Postgres 18 in **AWS Asia Pacific (Singapore)**.
Leave the other services off. For each, open **Connect**, turn **Connection pooling** off, and copy the connection string.
One long-running service has its own pool, and migrations need a direct connection.

## 2. Render

Create two web services from this repository:

| Field              | Value                                                                                                |
| ------------------ | ---------------------------------------------------------------------------------------------------- |
| Name               | `twiggy-genie-staging`, `twiggy-genie`                                                               |
| Language           | Docker                                                                                               |
| Branch             | `dev` for staging, `main` for production. Until the first release creates `main`, use `dev` for both |
| Region             | Singapore, next to the database                                                                      |
| Compute plan       | Free, or a paid plan for production so that it never sleeps                                          |
| `DATABASE_URL`     | The connection string of that environment's Neon project                                             |
| `CLIENT_IP_HEADER` | `CF-Connecting-IP`                                                                                   |
| `LLM_API_KEY`      | A Gemini key for Genie. Without one, everything else still works                                     |
| Health check path  | `/health`                                                                                            |
| Auto-deploy        | Off, because the workflows deploy after CI                                                           |

A free service sleeps after 15 minutes without traffic and takes about a minute to wake. A cron job that opens `/health`
every 10 minutes prevents that, and `/health` does not wake the database. All free services share 750 hours a month, and
one that never sleeps uses up to 744, so keep only production awake.

## 3. GitHub

Under **Settings → Secrets and variables → Actions**, add:

| Kind     | Name                           | Value                                                  |
| -------- | ------------------------------ | ------------------------------------------------------ |
| Secret   | `RENDER_API_KEY`               | From Render's account settings                         |
| Variable | `RENDER_STAGING_SERVICE_ID`    | Starts with `srv-`, in the service's dashboard address |
| Variable | `RENDER_PRODUCTION_SERVICE_ID` | The same, for production                               |

## Genie's daily limit

Gemini's free tier allows each model a number of requests a day, and one message to Genie takes three to five. When a
model has none left, Genie uses the next one in `LLM_BACKUP_MODELS`. All services that use keys from the same Google
project share these limits. For more, add billing in Google AI Studio.

## Changing the database

A rollback runs older code on the newer database, so each migration must keep the previous release working. To remove a
column, first release code that no longer uses it, and drop it in the next release.

## Checking a service by hand

```bash
uv run python -m scripts.smoke_test https://YOUR-SERVICE.onrender.com
```
