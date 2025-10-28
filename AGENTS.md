# Repository Guidelines

## Project Structure & Module Organization
- `web/` contains the Next.js client; pages live in `web/app`, shared UI helpers sit under `_components` or `_lib`, and static media belongs in `web/public`.
- `worker/` hosts the FastAPI service (`app/main.py`) plus ASR helpers (`asr_pipeline.py`, `to_markdown.py`); it expects media in `/data`, which is bind-mounted from the repo.
- `data/` stores sample audio, transcripts, and intermediate JSON artefacts for local experimentation.
- `docker-compose.yml` wires the web and API containers and exposes optional MinIO/Postgres profiles controlled via `.env.*` files.

## Build, Test, and Development Commands
- `cd web && npm install` once; then `npm run dev` serves the UI at `http://localhost:3000`.
- `npm run build` compiles the production bundle; `npm run start` runs that build inside the container or Node.
- `npm run lint` executes ESLint and TypeScript checks.
- `cd worker && python -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt` prepares the backend env.
- `uvicorn app.main:app --reload --port 5000` runs the FastAPI worker locally; `docker-compose up --build` spins up the full stack (add `--profile storage` or `--profile db` when needed).

## Coding Style & Naming Conventions
- TypeScript files use 2-space indentation, PascalCase components, and Next.js segment naming (example: `app/(dashboard)/page.tsx`).
- Keep Tailwind-first styling; extract reusable patterns into `web/app/_components`.
- Python modules follow PEP 8 with type hints; constants stay UPPER_SNAKE_CASE, route handlers use snake_case.
- Lint before commits (`npm run lint`); format Python with `python -m black worker` if installed, or match the existing style manually.

## Testing Guidelines
- No automated suite exists yet—add tests alongside features.
- Frontend: prefer React Testing Library or Playwright specs under `web/tests/`.
- Backend: create `worker/tests/` with pytest cases for pipelines; reuse clips from `data/` for deterministic fixtures.
- Always sanity-check long-running jobs against `data/*.m4a` and confirm SSE progress responses.

## Commit & Pull Request Guidelines
- The git history is empty; adopt Conventional Commits (e.g., `feat: add whisper progress stream`) and keep changes scoped.
- PRs should describe UI/API effects, list new environment variables, and cover migration steps for data directories.
- Include screenshots or short clips for UI tweaks and link issues or task IDs when available.
- Update documentation (`AGENTS.md`, `README.md`, env examples) whenever workflows or config knobs change.
