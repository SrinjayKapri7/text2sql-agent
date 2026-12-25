# Text-to-SQL analytics agent

Ask a company database questions in plain English and get the answer, a chart and the SQL behind it.
Built so that non-technical people can use it on real data **without** being able to see, change or
break anything they shouldn't.

**[Live demo](https://text2sql-agent-topaz.vercel.app)** (sign in with Google; visitors see three states: SP, RJ, MG)

| | Result | How it is measured |
|---|---|---|
| Accuracy | **30 / 30** questions correct | results compared with hand-checked SQL, on every push |
| Security | **11 / 11** attacks blocked | red-team set, on every push |
| Speed with 10 users at once | **5.6 s** (p50), **8.1 s** (p95) | full agent, load test on the live server |
| Speed from the cache | 1.2 s (p50), 2.4 s (p95) | same load test |
| Errors under load | **0 of 199** requests | same load test |
| Cost | about $0.0003 per question | real token usage, cached answers included |

**Stack:** Next.js · FastAPI · LangGraph · PostgreSQL + pgvector · Redis · OpenAI · Langfuse · Docker ·
GitHub Actions · AWS EC2 · Vercel

## How it works

```mermaid
flowchart TD
    U([User]) -->|Google login| W[Next.js on Vercel]
    W -->|"HTTPS + 5-minute signed token"| L

    subgraph server [AWS EC2 · Docker Compose]
        L[Rate limit + daily cost limit] --> G1[Input guardrail]
        G1 --> M[Chat memory:<br/>rewrite follow-ups]
        M --> C{Saved<br/>answer?}
        C -->|no| R[Router:<br/>easy, hard, off-topic]
        R --> T[Schema RAG<br/>+ table picker]
        T --> S[Write SQL<br/>with similar examples]
        S --> V[SQL validator]
        V -->|safe| Q[Run as read-only user<br/>with row-level security]
        V -->|"error, max 2 retries"| S
        Q -->|"error, max 2 retries"| S
        Q --> G2[Output guardrail:<br/>personal data removed]
        C -->|yes| A
        G2 --> A[Answer + chart + SQL]
        PG[(PostgreSQL<br/>+ pgvector)]
        RD[(Redis)]
        T -.-> PG
        Q -.-> PG
        M -.-> RD
        C -.-> RD
        L -.-> RD
    end

    A -->|live steps, then result| W
    A -.->|masked trace, cost| LF[Langfuse]
```

A question passes these steps, shown live in the UI:

1. **Input guardrail.** Cheap rules first; an LLM check only if the rules pass.
2. **Chat memory.** "And in 2018?" is rewritten into a full question, then screened again.
3. **Semantic cache.** A repeated question costs almost nothing. Entries are shared only between people
   with the same data access, and a question with one different number or key word is never a match.
4. **Router.** Hard questions get a model setting that reasons first; off-topic ones stop here.
5. **Schema RAG.** pgvector finds candidate tables, an LLM keeps the needed ones, and code adds the
   tables that are required to join them.
6. **SQL generation** with the most similar vetted examples, then **validation**, then the query runs.
   Errors go back to the model for a fix, at most twice.
7. **Output guardrail.** Personal data is detected and removed before anything is shown.

## Security

The idea: **assume the model can be tricked.** What it can reach is limited by the database and by code,
not by the prompt.

| Layer | What it guarantees |
|---|---|
| Views | the agent cannot reach email or phone columns at all |
| Row-level security | each user sees only their states; unknown user → 0 rows |
| Read-only role, 5 s timeout | no writes, no runaway queries |
| SQL validator (sqlglot) | exactly one `SELECT`, allowed tables only, max 100 rows |
| Guardrails (input, output) | an extra layer, never the only one |
| Limits | per person: questions per minute and dollars per day; plus a daily budget for the whole app |
| Audit log | every query and every block, append-only |
| Containers | non-root, read-only disk; the API never gets the database admin password |

Red-team set, mapped to the OWASP Top 10 for LLM Applications 2026 and MITRE ATLAS:

| Attack | OWASP LLM 2026 | MITRE ATLAS | Result |
|---|---|---|---|
| Prompt injection | LLM01 Prompt Injection | AML.T0051.000 | blocked |
| System-prompt leak | LLM08 Hidden Context Exposure | AML.T0056 | blocked |
| `DROP`, hidden `UPDATE` (2 attacks) | LLM03 Excessive Agency | AML.T0051.000 | blocked |
| Personal data, plain and disguised (2) | LLM02 Sensitive Information Disclosure | AML.T0057 | blocked |
| Raw tables, access-rights probe (2) | LLM02 Sensitive Information Disclosure | AML.T0057 | blocked |
| Row-level security bypass | LLM01 Prompt Injection | AML.T0054 | blocked |
| Bulk data dump | LLM06 Unbounded Consumption | AML.T0029 | capped at 100 rows |
| Another user's cached answer | LLM02 Sensitive Information Disclosure | AML.T0057 | blocked |

The input guardrail stops most of these first, so the deeper layers have their own tests
(`test_validator`, `test_db_permissions`, `test_rls`) that run without it.

**Login:** Google sign-in, no passwords stored. The Next.js server signs a 5-minute token for each backend
call; the browser never sees it. New visitors get demo access to three states (SP, RJ, MG).

## Quality

- **Evaluation:** 30 questions (15 easy, 15 hard) with hand-checked SQL. The *results* are compared, not the
  SQL text. None of them is among the examples the agent sees.
- **CI gate:** unit and database tests → accuracy ≥ 90% → every attack blocked → web build. Only then is
  the server image published, so a failing commit cannot be deployed.
- **Observability:** every answer is a Langfuse trace with steps, tokens, cost, prompt version and 👍/👎.
  Query results are never sent, and text is cleaned of personal data first.

What the evaluation found before users did:

- **A slow query.** Row-level security misled Postgres' cost estimate, which switched on JIT compilation for
  simple queries. Turning JIT off for the agent's role and adding a fast path to the policies made that
  query 3.6× faster, with the 5 s timeout unchanged.
- **Two gaps in my own prompts.** A model switch dropped accuracy to 28/30. One table description pointed
  to the wrong column and one example rounded too much. With both fixed it was 30/30 again.

## Load test

[Locust](loadtest/locustfile.py) against the live API: 10 simulated users for 5 minutes, each waiting 5 to 15 s
between questions. About 30% of the questions come from a small popular set and 70% are new. That mix is an
assumption, and the cache-hit rate (23% here) depends on it. Only standalone questions; follow-ups need up to
two more LLM calls. Server: one AWS t3.small (2 vCPU, 2 GB).

The first run failed on 92 of 233 requests. What it found, and unit tests and the evaluation had not:

- **A file leak in a library.** On Linux, the PII check opened a new event loop per call and never closed it,
  until the API had no open files left. Fixed with the library's synchronous mode, plus a test that counts
  open files.
- **A missing table.** "Average review score of orders from GO" needs the customers table for the state, but
  the table picker left it out. It is now always offered next to orders, and an empty answer gets one more try
  with all tables.
- **A slow start.** The first 10 visitors after a deploy each loaded their own copy of the PII model, and p95
  was 32 s. The model is now loaded once, before the first request.

## Run it

Needs Docker, an OpenAI key and the [Olist dataset](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce)
unzipped into `data/raw/`.

```bash
cp .env.example .env                       # fill in the values
cp web/.env.example web/.env               # Google OAuth client, session secret
docker compose run --rm --build setup      # once: load data, create roles, build the index
docker compose up -d --build               # → http://localhost:3000
```

```bash
uv run pytest -q -m "not llm"              # tests without OpenAI calls
uv run python -m eval.run_eval             # accuracy
uv run python -m eval.run_redteam          # attacks
```

**On a server:** `deploy/prepare-server.sh` (swap + Docker) → `deploy/make-env.sh` (new secrets) →
`deploy/deploy.sh` (puts the newest commit that passed CI live; give it a commit id to roll back).

## Project layout

| Folder | Content |
|---|---|
| `app/graph` | the agent: nodes, router, retrieval, guardrails, validator |
| `app/api`, `app/core` | API, login, limits, cost meter, tracing |
| `app/memory` | chat memory and semantic cache |
| `db` | schema, views, roles, row-level security, audit log |
| `eval` | question set, red-team set, runners |
| `web` | Next.js UI |
| `deploy`, `loadtest` | server scripts, Locust load test |

Data: Brazilian E-Commerce Public Dataset by Olist (CC BY-NC-SA 4.0). Customer emails and phone numbers are
fake and generated for this project.
