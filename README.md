# Bugs & Buds

A devlog web app where developers can build in public. Live at [atal-devlog.onrender.com](https://atal-devlog.onrender.com).

## Features

- Registration and login, with Argon2 password hashing and session-based auth
- Write, edit and delete your own devlog posts
- Explore page with the latest posts and posts from people you follow, plus a list of accounts
- Tech projects on each profile, managed by their owner
- User profiles, following, and search across people and posts
- JSON API for posts

## Tech

Python, FastAPI, SQLAlchemy, PostgreSQL (Neon), Jinja2, Docker, pytest, GitHub Actions, Render

## Run it locally

Needs [uv](https://docs.astral.sh/uv/) and a PostgreSQL database. Create a `.env` file with:

```
DATABASE_URL=postgresql://user:password@localhost:5432/your_db
SECRET_KEY=any-long-random-string
```

Then run:

```
uv sync
uv run uvicorn app.main:app --reload
```

## Tests

`uv run pytest -v`

The tests use their own database, named after yours with `_test` added. It is recreated on every run, so your own data is left alone. Your database user needs permission to create databases.

GitHub Actions runs the tests against a real PostgreSQL service on every push to `main`.
