# SabiRoute WP-00 — Master Configuration and Parameter Register

| Parameter | Classification | Actual value / default | Allowed range / accepted values | Declared and consumed | Environment override | Security / reliability implications | Existing evidence and date | Required tests | Remaining risk / dependency | Required final disposition |
|---|---|---|---|---|---|---|---|---|---|---|

| Project name | Package metadata | sabiroute | any non-empty string | pyproject.toml [project] | none | Low | pyproject.toml (current) | install smoke test | none | none |
| Project version | Package metadata | 0.1.0 | semver | pyproject.toml [project] | none | Low | pyproject.toml (current) | install smoke test | none | none |
| Python version | Runtime requirement | >=3.11,<3.14 | Python 3.11-3.13 | pyproject.toml [project] | none | Medium (compatibility) | pyproject.toml (current) | clean install test | none | none |
| litellm | Runtime dependency | >=1.110.2 (pyproject.toml:31) | >=1.110.2 | pyproject.toml [project.dependencies] | none | High (version skew with docker-compose.yml:8 v1.103.0) | pyproject.toml, docker-compose.yml (current) | clean install/import test | version skew unresolved | owner-approved pin |
| fastapi | Runtime dependency | >=0.115.0 | >=0.115.0 | pyproject.toml | none | Medium | pyproject.toml (current) | clean install test | none | none |
| uvicorn[standard] | Runtime dependency | >=0.34.0 | >=0.34.0 | pyproject.toml | none | Medium | pyproject.toml (current) | clean install test | none | none |
| pydantic | Runtime dependency | >=2.10.0 | >=2.10.0 | pyproject.toml | none | Medium | pyproject.toml (current) | clean install test | none | none |
| pydantic-settings | Runtime dependency | >=2.7.0 | >=2.7.0 | pyproject.toml | none | Medium | pyproject.toml (current) | clean install test | none | none |
| pyyaml | Runtime dependency | >=6.0.2 | >=6.0.2 | pyproject.toml | none | Low | pyproject.toml (current) | clean install test | none | none |
| httpx | Runtime dependency | >=0.28.0 | >=0.28.0 | pyproject.toml | none | Medium | pyproject.toml (current) | clean install test | none | none |
| redis | Runtime dependency | >=5.2.0 | >=5.2.0 | pyproject.toml | none | Medium | pyproject.toml (current) | clean install test | none | none |
| psycopg[binary] | Runtime dependency | >=3.2.0 | >=3.2.0 | pyproject.toml | none | Medium | pyproject.toml (current) | clean install test | none | none |
| sqlalchemy | Runtime dependency | >=2.0.0 | >=2.0.0 | pyproject.toml | none | Medium | pyproject.toml (current) | clean install test | none | none |
| python-dotenv | Runtime dependency | >=1.0.1 | >=1.0.1 | pyproject.toml | none | Low | pyproject.toml (current) | clean install test | none | none |
| structlog | Runtime dependency | >=25.1.0 | >=25.1.0 | pyproject.toml | none | Low | pyproject.toml (current) | clean install test | none | none |
| pytest | Dev dependency | >=8.3.0 | >=8.3.0 | pyproject.toml [project.optional-dependencies].dev | none | Low | pyproject.toml (current) | test run | none | none |
| pytest-asyncio | Dev dependency | >=0.25.0 | >=0.25.0 | pyproject.toml | none | Low | pyproject.toml (current) | test run | none | none |
| pytest-cov | Dev dependency | >=6.0.0 | >=6.0.0 | pyproject.toml | none | Low | pyproject.toml (current) | test run | none | none |
| ruff | Dev dependency | >=0.9.0 | >=0.9.0 | pyproject.toml | none | Low | pyproject.toml (current) | lint run | none | none |
| mypy | Dev dependency | >=1.14.0 | >=1.14.0 | pyproject.toml | none | Low | pyproject.toml (current) | type check run | none | none |
| pre-commit | Dev dependency | >=4.0.0 | >=4.0.0 | pyproject.toml | none | Low | pyproject.toml (current) | lint run | none | none |
| opentelemetry-api | OTel extra | >=1.27.0 | >=1.27.0 | pyproject.toml [project.optional-dependencies].otel | none | Medium (optional) | pyproject.toml (current) | OTel export test | none | none |
| opentelemetry-sdk | OTel extra | >=1.27.0 | >=1.27.0 | pyproject.toml | none | Medium (optional) | pyproject.toml (current) | OTel export test | none | none |
| opentelemetry-exporter-otlp-proto-http | OTel extra | >=1.27.0 | >=1.27.0 | pyproject.toml | none | Medium (optional) | pyproject.toml (current) | OTel export test | none | none |
| litellm Docker image | Deployment value | ghcr.io/berriai/litellm:v1.103.0 | fixed version | docker-compose.yml: litellm service | none | High (version skew with pyproject) | docker-compose.yml (current) | clean Compose up + import check | version skew | owner-approved pin |
| postgres image | Deployment value | postgres:16-alpine | fixed | docker-compose.yml | none | Medium | docker-compose.yml (current) | Compose up test | none | none |
| redis image | Deployment value | redis:7-alpine | fixed | docker-compose.yml | none | Medium | docker-compose.yml (current) | Compose up test | none | none |
| LITELLM_MASTER_KEY | Secret | required in compose (no default) | non-empty secret | docker-compose.yml environment; security/auth.py | compose env | High (gateway-to-LiteLLM auth) | docker-compose.yml (current) | compose up + gateway health | missing key blocks startup | required for Compose deployment |
| LITELLM_SALT_KEY | Secret | required in compose (no default) | non-empty secret | docker-compose.yml environment | compose env | High (LiteLLM salt) | docker-compose.yml (current) | compose up + gateway health | missing key blocks startup | required for Compose deployment |
| DATABASE_URL | Connection string | postgresql://user:pass@postgres:5432/db (from POSTGRES_*) | valid PostgreSQL URL | gateway.py; docker-compose.yml | env override | High (durable state) | docker-compose.yml (current) | migration + restart test | unset default | required for persistence |
| REDIS_HOST | Host | redis | hostname | gateway.py | env override | Medium (cache/rate limits) | gateway.py (current) | Redis connection test | unset default | default redis service |
| REDIS_PORT | Port | 6379 | 1-65535 | gateway.py | env override | Medium | gateway.py (current) | Redis connection test | unset default | default 6379 |
| REDIS_DB | Database | 0 | 0-15 | gateway.py | env override | Medium | gateway.py (current) | Redis connection test | unset default | default 0 |
| REDIS_PASSWORD | Secret | required in compose | non-empty secret | gateway.py; docker-compose.yml | env override | High (Redis auth) | docker-compose.yml (current) | compose up + Redis ping | unset default | required for Compose |
| SABIROUTE_CONFIG_PATH | Config path | config.yaml (default) | file path | gateway.py | env override | Medium (config location) | gateway.py (current) | config load test | unset default | default config.yaml |
| SABIROUTE_ROUTES_PATH | Routes path | computed default | file path | gateway.py | env override | Medium | gateway.py (current) | route load test | unset default | none |
| SABIROUTE_COMBOS_PATH | Combos path | unset (no default) | file path | gateway.py | env override | Medium | gateway.py (current) | combos test | unset default | none |
| SABIROUTE_LITELLM_URL | LiteLLM base URL | http://litellm:4000 in compose; unset default | URL | gateway.py; docker-compose.yml | env override | High (execution boundary) | gateway.py (current); docker-compose.yml (current) | gateway request test | unset default | default litellm service in compose |
| SABIROUTE_FREEPOOL_ENABLED | Feature flag | off (default) | true/False | gateway.py | env override | Medium (feature gating) | gateway.py (current) | feature flag test | unset default | default off |
| SABIROUTE_FREEPOOL_DEPLOYMENTS | Free Pool deployments | unset | list of deployment names | gateway.py | env override | Medium | gateway.py (current) | Free Pool test | unset default | none |
| SABIROUTE_ADMIN_KEY | Secret | unset (required for admin auth) | non-empty secret | security/auth.py | env override | High (admin auth) | security/auth.py (current) | admin auth test | unset default | required for admin auth |
| SABIROUTE_ADMIN_VIEWER_KEY | Secret | unset | non-empty secret | security/auth.py | env override | High (admin viewer) | security/auth.py (current) | admin viewer test | unset default | none |
| SABIROUTE_ADMIN_OPERATOR_KEY | Secret | unset | non-empty secret | security/auth.py | env override | High (admin operator) | security/auth.py (current) | admin operator test | unset default | none |
| SABIROUTE_RECOVERY_DIR | Recovery directory | unset | directory path | context_intelligence/recovery/factory.py | env override | Medium (local recovery) | source (current) | recovery test | unset default | none |
| SABIROUTE_OTEL_ENABLED | Feature flag | off (default) | true/False | config/models.py; pyproject.toml otel extra | env override | Medium (telemetry export) | config/models.py (current) | OTel export test | unset default | default off |
| SABIROUTE_GATEWAY_URL | Gateway URL | http://127.0.0.1:8000 | URL | seat_cli.py | env override | Low | seat_cli.py (current) | seat CLI test | unset default | default loopback |
| OPENAI_API_KEY | Provider credential | unset in compose (defaults to empty) | non-empty secret when used | docker-compose.yml; providers | env override | High (provider access) | docker-compose.yml (current) | provider adapter test | unset default | none |
| ANTHROPIC_API_KEY | Provider credential | unset in compose (defaults to empty) | non-empty secret when used | docker-compose.yml; providers | env override | High (provider access) | docker-compose.yml (current) | provider adapter test | unset default | none |
| POSTGRES_USER | DB user | sabiroute (default) | any valid user | docker-compose.yml; gateway.py | env override | Medium (DB access) | docker-compose.yml (current) | compose up test | sabiroute | default sabiroute |
| POSTGRES_DB | DB name | sabiroute (default) | any valid name | docker-compose.yml; gateway.py | env override | Medium | docker-compose.yml (current) | compose up test | sabiroute | default sabiroute |
| POSTGRES_PASSWORD | DB password | required in compose | non-empty secret | docker-compose.yml | env override | High (DB auth) | docker-compose.yml (current) | compose up test | unset default | required for Compose |
| REDIS_PASSWORD | Redis password | required in compose | non-empty secret | gateway.py; docker-compose.yml | env override | High (Redis auth) | docker-compose.yml (current) | compose up test | unset default | required for Compose
