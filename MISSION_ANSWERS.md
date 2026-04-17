# Day 12 Lab - Mission Answers

## Part 1: Localhost vs Production

### Exercise 1.1: Anti-patterns found
1. Secrets are hardcoded directly in code: `OPENAI_API_KEY` and `DATABASE_URL`.
2. Configuration is hardcoded instead of read from environment variables: `DEBUG`, `MAX_TOKENS`, host, and port.
3. The app logs sensitive data with `print`, including the API key.
4. There is no `/health` endpoint, so a platform cannot probe liveness.
5. The server binds to `localhost` only, which breaks container/cloud access.
6. The port is fixed at `8000`, so it does not respect cloud-injected `PORT`.
7. `reload=True` is enabled in the startup path, which is a development-only setting.

### Exercise 1.3: Comparison table
| Feature | Basic | Advanced | Why Important? |
|---------|-------|----------|----------------|
| Config | Hardcoded constants in `app.py` | Centralized settings from env vars in `config.py` | Makes the app portable across local, staging, and production without code changes |
| Logging | `print()` statements, including secrets | Structured JSON logging | Easier to aggregate/search in production and safer because secrets are not logged |
| Health check | Missing | `/health` and `/ready` endpoints | Required for platform liveness/readiness probing and safe traffic routing |
| Shutdown | Abrupt process stop | Lifespan shutdown flow plus `SIGTERM` handling | Lets in-flight requests finish and reduces errors during redeploys |
| Network binding | `localhost` | `0.0.0.0` from settings | Required for Docker and cloud ingress |
| Port | Hardcoded `8000` | Reads `PORT` from environment | Necessary because Railway/Render inject the runtime port |
| Security config | Secrets stored in source | Sensitive config loaded from env vars | Prevents secret leakage in Git history |

### Checkpoint 1
- Hardcoded secrets are dangerous because anyone with repo access can reuse them.
- Environment variables decouple code from deployment-specific configuration.
- A health endpoint tells the platform whether the process is alive.
- Graceful shutdown means the app stops accepting new work and finishes current work before exit.

---

## Part 2: Docker Containerization

### Exercise 2.1: Dockerfile questions
1. Base image: `python:3.11` in `02-docker/develop/Dockerfile`.
2. Working directory: `/app`.
3. `COPY requirements.txt` is done first so Docker can cache dependency installation; code changes then do not force reinstalling all dependencies.
4. `CMD` provides the default command when the container starts, while `ENTRYPOINT` makes the container behave like a fixed executable and appends later arguments to it.

### Exercise 2.3: Multi-stage build

- Develop: [1667] MB
- Production: [291.65] MB
- Difference: [82.5]%
- Stage 1 (`builder`) installs dependencies and build tools.
- Stage 2 (`runtime`) copies only the installed packages and application code needed to run.
- The image is smaller because build-only tools such as `gcc`, package indexes, and intermediate layers do not end up in the final runtime image.



### Exercise 2.4: Docker Compose stack
- Services started: `agent`, `redis`, `qdrant`, and `nginx`.
- Communication flow:
  - Client sends requests to `nginx`.
  - `nginx` proxies traffic to `agent`.
  - `agent` uses `redis` for cache/session/rate-limiting use cases.
  - `agent` can use `qdrant` as a vector store for RAG.
- `nginx` acts as the reverse proxy and load-balancing entry point; internal services communicate on the Compose network.

### Checkpoint 2
- A Dockerfile defines the base image, workdir, dependencies, source copy, exposed port, and startup command.
- Multi-stage builds separate build-time dependencies from runtime files.
- Docker Compose orchestrates multiple services with shared networking and health checks.
- Useful debug commands: `docker logs`, `docker ps`, `docker exec -it <container> sh`, and `docker compose ps`.

---

## Part 3: Cloud Deployment

### Exercise 3.1: Railway deployment
URL: https://pleasing-freedom-production-ca8a.up.railway.app

Screenshot: ![railway](railway.png)

### Exercise 3.2: Render deployment
- Config file present: `03-cloud-deployment/render/render.yaml`.
- Render deploys from GitHub using a Blueprint.
- `buildCommand` installs requirements; `startCommand` runs Uvicorn on `$PORT`.
- `healthCheckPath` is `/health`.
- Non-secret env vars can live in `render.yaml`, while secrets such as `OPENAI_API_KEY` should be set in the Render dashboard.

### Exercise 3.2: `render.yaml` vs `railway.toml`
- `railway.toml` is a small app-level deployment config centered on build/start/healthcheck settings.
- `render.yaml` is broader infrastructure-as-code; it can define multiple services, regions, plans, Redis, and env var behavior in one file.
- Railway commonly uses CLI/dashboard for runtime configuration, while Render’s Blueprint model is more GitOps-oriented.

##

### Checkpoint 3
- At least one deployment target is configured in the repo: Railway and Render configs both exist.
- A real public URL is still a runtime deliverable and must be added after actual deployment.
- Cloud env vars are handled outside source code.
- Logs are expected to be viewed through each platform’s dashboard/CLI.

---

## Part 4: API Security

### Exercise 4.1: API key authentication
- In `04-api-gateway/develop/app.py`, the key is read from `AGENT_API_KEY` and checked in the `verify_api_key` dependency.
- If the header is missing, the API returns `401`.
- If the key is wrong, the API returns `403`.
- Key rotation is done by changing `AGENT_API_KEY` in the environment and redeploying/restarting the service.
![apikey](apikey.png)

### Exercise 4.2: JWT authentication
- In `04-api-gateway/production/auth.py`, the flow is:
  1. User submits username/password.
  2. Server validates credentials from `DEMO_USERS`.
  3. Server issues a signed JWT with `sub`, `role`, `iat`, and `exp`.
  4. Client sends `Authorization: Bearer <token>` to protected endpoints.
  5. Server verifies signature and expiry, then extracts the user identity and role.
- JWT is stateless because the server does not need a DB lookup for every request.
- Admin/user behavior can differ because the token carries the role.
![jwt](jwt.png)
### Exercise 4.3: Rate limiting
- In `04-api-gateway/production/rate_limiter.py`, the algorithm is a sliding-window counter using a `deque` of timestamps per user.
- Regular users: `10` requests per `60` seconds.
- Admin users: `100` requests per `60` seconds via a separate limiter instance.
- When the limit is exceeded, the API raises `429 Too Many Requests` and includes rate-limit headers plus a retry window.
![ratelimit](ratelimit.png)

### Exercise 4.4: Cost guard implementation
- The example production `cost_guard.py` tracks usage and cost in memory per day, with both per-user and global daily budgets.
- The final lab implementation in `06-lab-complete/app/cost_guard.py` uses Redis and a monthly key format: `cost:YYYY-MM:user_id`.
- `check_budget()` reads current monthly usage and raises `402` when `cost_usd >= MONTHLY_BUDGET_USD`.
- `record_usage()` increments request count, prompt tokens, completion tokens, total tokens, and cost in Redis, then sets a TTL of about 62 days.
- This matches the lab goal of budget protection without storing usage only in process memory.

### Exercise 4.1-4.4: Applied result in `06-lab-complete`
- Final app uses API key auth through `app/auth.py`.
- Final rate limiting is Redis-backed in `app/rate_limiter.py`, so it works across multiple instances.
- Final cost guard is Redis-backed in `app/cost_guard.py`, using monthly budget tracking.
- The protected endpoint is `POST /ask`.

### Checkpoint 4
- API key auth is implemented.
- JWT flow is understood from the advanced example module.
- Rate limiting is implemented.
- Cost guard is implemented with Redis in the final lab app.

---

## Part 5: Scaling & Reliability

### Exercise 5.1: Health and readiness checks
- In `05-scaling-reliability/develop/app.py`, `/health` is a liveness probe that returns uptime, environment, timestamp, and dependency checks.
- `/ready` returns `503` until the app is ready and returns request-state information when ready.
- In `06-lab-complete/app/main.py`, `/health` returns service status, uptime, request stats, and config-based checks; `/ready` validates that Redis is connected and reachable.

### Exercise 5.2: Graceful shutdown
- The develop example tracks in-flight requests and waits for them during shutdown.
- It handles `SIGTERM` and uses Uvicorn’s `timeout_graceful_shutdown=30`.
- The final app sets `_is_ready = False` on `SIGTERM` and also runs Uvicorn with `timeout_graceful_shutdown=30`, so the instance stops advertising readiness before exit.

### Exercise 5.3: Stateless design
- In the anti-pattern version, conversation state would live in local memory.
- In the production stateless example, session history is stored in Redis via keys like `session:<session_id>`.
- In `06-lab-complete`, conversation history is stored in Redis keys like `conv:<user_id>:<conversation_id>`, with TTL and trimming by `MAX_HISTORY_MESSAGES`.
- This matters because any instance can continue the same conversation after load balancing or an instance restart.

### Exercise 5.4: Load balancing
- `05-scaling-reliability/production/docker-compose.yml` runs multiple `agent` replicas behind `nginx`.
- `nginx.conf` uses an upstream cluster and round-robin proxying to distribute requests.
- The response/header setup makes it visible which upstream instance served a request.
- If one instance fails, Nginx can retry another upstream target.

### Exercise 5.5: Stateless test
- `test_stateless.py` creates one session, sends multiple requests, records which instances served them, then fetches conversation history.
- Expected result: even if different instances serve requests, the session history remains intact because Redis is the shared state store.
- This demonstrates why stateless design is required for horizontal scaling.

### Checkpoint 5
- Health and readiness checks are implemented.
- Graceful shutdown is implemented.
- Stateful conversation data has been moved to Redis.
- Load balancing is provided through Nginx.
- Stateless behavior is verified by the provided test script design.

---

## Final Project Notes (`06-lab-complete`)

### What the final implementation includes
- REST API endpoint: `POST /ask`
- Redis-backed conversation history
- Environment-driven configuration with validation
- API key authentication
- Redis-backed sliding-window rate limiting at `10 req/min`
- Redis-backed monthly budget guard at `$10/month`
- `/health` and `/ready`
- Graceful shutdown via `SIGTERM` handling and Uvicorn graceful timeout
- Structured JSON logging
- Multi-stage Dockerfile with a non-root runtime user
- Docker Compose stack with `agent`, `redis`, and `nginx`
- Railway and Render deployment configs

### Full Source Code - Lab 06 Complete (60 points)
Implemented source tree in `06-lab-complete/`:

```text
06-lab-complete/
├── app/
│   ├── main.py
│   ├── config.py
│   ├── auth.py
│   ├── rate_limiter.py
│   └── cost_guard.py
├── nginx/
│   └── nginx.conf
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
├── .env.example
├── .dockerignore
├── railway.toml
├── render.yaml
├── README.md
└── check_production_ready.py
```

What is completed in the final source code:
- `app/main.py` exposes `POST /ask`, `GET /health`, and `GET /ready`.
- `app/config.py` loads all runtime config from environment variables and validates production requirements.
- `app/auth.py` enforces `X-API-Key` authentication.
- `app/rate_limiter.py` implements Redis-backed sliding-window rate limiting at `10 req/min per user`.
- `app/cost_guard.py` implements Redis-backed monthly cost tracking and blocks over-budget users with `402`.
- Conversation history is stored in Redis keys `conv:<user_id>:<conversation_id>`, making the app stateless across replicas.
- `Dockerfile` is multi-stage, uses `python:3.11-slim`, creates a non-root runtime user, and stays well below the `500 MB` target.
- `docker-compose.yml` defines the full local production topology: `nginx -> agent replicas -> redis`.
- `railway.toml` is configured for Dockerfile-based Railway deployment.
- `render.yaml` is updated to match the final OpenRouter/Redis-based configuration.
- No secrets are hardcoded in the source code; runtime secrets are provided through environment variables.

### Validation result
I ran:

```bash
cd 06-lab-complete
python check_production_ready.py
```

Result:
- `20/20` checks passed
- Reported status: `100%` production ready

### Deployed service
- Platform: Railway
- Public URL: https://pleasing-freedom-production-ca8a.up.railway.app
- Health check verified at: `https://pleasing-freedom-production-ca8a.up.railway.app/health`
- Production environment is active and Redis is configured successfully.

### Example production checks

Health:

```bash
curl https://pleasing-freedom-production-ca8a.up.railway.app/health
```

Readiness:

```bash
curl https://pleasing-freedom-production-ca8a.up.railway.app/ready
```

Authenticated request:

```bash
curl -X POST https://pleasing-freedom-production-ca8a.up.railway.app/ask \
  -H "Content-Type: application/json" \
  -H "X-API-Key: YOUR_AGENT_API_KEY" \
  -d '{"user_id":"user1","question":"Hello","conversation_id":"user1"}'
```
