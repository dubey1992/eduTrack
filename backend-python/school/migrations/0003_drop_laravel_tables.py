"""Drops the seven tables Laravel kept for itself (docs/schema-to-python.md, S5).

The baseline left them out, so a database the Django migrations built never
had them; only a database Laravel built does - production and the old dev
databases. Nothing in Python reads them: the queue has its own table
(queued_jobs), the cache is files, and sessions are bearer tokens.

`migrations` was Laravel's history of its 138 migrations. Since S4 the
history that counts is django_migrations, and the Laravel migrations
themselves are gone from the repository.

IF EXISTS, so it does nothing where they never existed. Reversing does not
bring them back: nothing would use them.
"""

from django.db import migrations

LARAVEL_TABLES = ("migrations", "jobs", "job_batches", "failed_jobs", "cache", "cache_locks", "sessions")


class Migration(migrations.Migration):
    dependencies = [("school", "0002_starter_content")]

    operations = [
        migrations.RunSQL(
            [f"DROP TABLE IF EXISTS {table}" for table in LARAVEL_TABLES],
            reverse_sql=migrations.RunSQL.noop,
        ),
    ]
