# Contributing

Use the setup commands in the [README](README.md). Develop against an isolated local database and keep captured events synthetic. API code lives in `apps/api`, UI code in `apps/web`, and the independently installable Python library in `packages/python-sdk`.

For an API change, add focused tests around the public route, migrations, concurrent updates or project scope as applicable. If the schema changes, generate a migration against a database already at the current revision, inspect both directions, then run `alembic upgrade head` and `alembic check` against PostgreSQL and SQLite. For UI changes, exercise the affected viewport and keyboard path in addition to TypeScript checks. Update documentation for visible behavior and deployment options.

Use focused commits and preserve lockfile updates with their manifest changes. The GitHub Actions pipeline checks Python and frontend code, PostgreSQL migrations, dependencies and the application image. Review what is staged before publishing.
