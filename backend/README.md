# AegisReview backend

FastAPI, SQLAlchemy, Alembic, PostgreSQL, JWT authentication, bcrypt password hashing, analysis history, support tickets, and PDF export.

For full setup, role bootstrap, optional AI configuration, and test commands, see the project [README](../README.md).

## Local API

1. Copy `.env.example` to `.env`.
2. Replace the `SECRET_KEY` placeholder with `python -c "import secrets; print(secrets.token_urlsafe(48))"`.
3. Configure `DATABASE_URL`.
4. Install `requirements.txt`, run `alembic upgrade head`, then launch `uvicorn app.main:app --reload`.

All analysis and support APIs require a bearer access token. Public registration always creates a `user`; admin assignment is a trusted administrative action.

## Analysis behavior

The built-in analyzer is a deterministic static-rule scanner, not a claim of exhaustive security analysis. It persists only review metadata and finding snippets, not complete submitted source. Optional OpenAI-compatible analysis is disabled by default, uses a backend-only secret, and requires explicit per-request consent before source leaves the server.
