# Deploy on Render (free) with Neon

Render's free instance has 512 MB and no separate worker, so this setup differs from Docker Compose:

| Part | Docker Compose | Render |
|---|---|---|
| Orchestration | n8n, three workflows | Built in (`ORCHESTRATOR=builtin`), same steps and job services |
| Worker | Separate container | Runs beside the web server (`backend/render-start.sh`) |
| Database | PostgreSQL container | Neon PostgreSQL |
| Backups, monitoring containers | Optional profiles | Not included |

## Steps
1. **Neon:** create a project. Copy the **direct** connection string (turn connection pooling off); it starts with `postgresql://` and ends with `sslmode=require`.
2. **Render:** New, then Blueprint, then choose this repository. Render reads `render.yaml`.
3. Fill in the values Render asks for:

| Variable | Value |
|---|---|
| `DATABASE_URL` | the Neon connection string |
| `APP_BASE_URL` | your service address, for example `https://raven-xxxx.onrender.com` (set it after the first deploy if unknown) |
| `LLM_API_KEY` | a Groq key, or leave empty |
| `GITHUB_TOKEN` | a read-only GitHub token; without it GitHub allows 60 requests an hour |
| `SMTP_*` | Brevo SMTP settings, or leave empty |

4. Deploy, then open `/health/ready` and `/health/orchestrator`. Both should report ready.
5. Sign up, analyse a small Python repository, and ask one question.
6. **Administrator:** after signing up, run this in Neon's SQL editor with your own address:

```sql
UPDATE users SET role = 'admin' WHERE email = 'you@example.com';
```

## Limits to expect
- The service sleeps after a period without visitors; the next visit takes about a minute.
- One analysis runs at a time, and repositories with more than 400 Python files are limited by `MAX_PYTHON_FILES`.
- If the service restarts during an analysis, the worker picks it up again.
- Email delivery and the AI provider have to be confirmed on the live service.

## Checked locally
The same image and start command ran under a 512 MB memory limit with a separate PostgreSQL: two repositories and one pull-request review completed, with sampled memory peaking near 205 MB. This is not a test on Render or Neon.

## Checked on the live service (2026-12-08)
At https://raven-8oqe.onrender.com: health checks, sign-up, analysis of `pallets/itsdangerous` (27 s) and `pallets/flask` (49 s), source-cited answers, one pull-request review and account deletion. AI-written answers were not available (the provider rejected the key) and email was not tested.
