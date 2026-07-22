# Third-Party Notices

This repository does not vendor third-party source code. Packages and container images are installed from their
respective registries and remain subject to their own licenses. The tables below record the direct dependencies used
by the v0.1.0 release candidate; transitive dependencies can be inspected from `backend/requirements.lock`,
`frontend/package-lock.json`, and the built container image.

## Python application dependencies

| Dependency | License |
|---|---|
| Alembic | MIT |
| asyncpg | Apache-2.0 |
| Beautiful Soup | MIT |
| Celery | BSD-3-Clause |
| FastAPI | MIT |
| HTTPX | BSD-3-Clause |
| openpyxl | MIT |
| pgvector Python | MIT |
| pypdf | BSD-3-Clause |
| pydantic-settings | MIT |
| pwdlib | MIT |
| PyJWT | MIT |
| python-docx | MIT |
| python-multipart | Apache-2.0 |
| redis-py | MIT |
| SQLAlchemy | MIT |
| Uvicorn | BSD-3-Clause |

`PyMuPDF` was removed before public release because its AGPL/commercial dual licensing was not a suitable match for
this source-available portfolio license. PDF text extraction now uses BSD-licensed `pypdf`.

## Frontend dependencies

| Dependency | License |
|---|---|
| @lucide/vue | ISC |
| Pinia | MIT |
| Vue | MIT |
| Vue Router | MIT |
| @vitejs/plugin-vue | MIT |
| @vue/test-utils | MIT |
| jsdom | MIT |
| TypeScript | Apache-2.0 |
| Vite | MIT |
| Vitest | MIT |
| vue-tsc | MIT |

## Runtime and container dependencies

| Component | License or terms |
|---|---|
| Python | Python Software Foundation License |
| Node.js | MIT and bundled third-party notices |
| Nginx | BSD-2-Clause |
| PostgreSQL | PostgreSQL License |
| pgvector extension | PostgreSQL License |
| Redis 7.4 | RSALv2 or SSPLv1; review Redis terms before offering a managed service |
| Docker Compose | Apache-2.0 |

Alibaba Cloud Model Studio models and APIs are not redistributed by this repository. Their use is governed by the
provider account, model, pricing, and service terms selected by the operator.

This notice is an engineering inventory, not legal advice. Before commercial distribution, regenerate a complete
software bill of materials from the actual release image and have the intended use reviewed appropriately.
