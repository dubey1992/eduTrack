"""The starter help articles and blog posts, from school/starter_content/.

The same pages, with the same rules, as the three Laravel migrations that
loaded them (2026_11_09_100000, 2026_11_15_090000, 2026_11_18_090000):

- site-pages/: help articles go live at once; blog posts arrive as
  unpublished drafts for the Super Admin to read and publish.
- site-pages-2026-11/ and site-pages-2026-11-b/: blog posts, published.

Each file starts with `key: value` lines between `---` lines (kind, slug,
title, summary, and a topic or an author); the rest is the page text.

A page whose address is already taken is left alone, so a database that
already has these pages - every existing one - is not touched, and a draft
somebody deleted is not brought back by a later run. Reversing removes
nothing: by then these are pages somebody may have edited.
"""

import re
from pathlib import Path

from django.conf import settings
from django.db import migrations
from django.utils import timezone

CONTENT = Path(__file__).resolve().parents[1] / "starter_content"
FRONT_MATTER = re.compile(r"\A---\n(.*?)\n---\n(.*)\Z", re.S)
DEFAULT_AUTHOR = "School365ai Team"


def read(file: Path) -> tuple[dict[str, str], str]:
    text = file.read_text(encoding="utf-8").replace("\r\n", "\n")
    parts = FRONT_MATTER.match(text)
    if not parts:
        raise ValueError(f"No front matter in {file}.")

    meta = {}
    for line in parts.group(1).split("\n"):
        if ":" in line:
            key, value = line.split(":", 1)
            meta[key.strip()] = value.strip()

    for required in ("kind", "slug", "title"):
        if not meta.get(required):
            raise ValueError(f"{file} has no {required}.")

    return meta, parts.group(2).strip()


def starter_page(meta: dict[str, str], body: str, now) -> dict:
    """The first batch: help articles live, blog posts as drafts."""
    live = meta["kind"] == "help"
    summary = meta.get("summary")
    author = meta.get("author", DEFAULT_AUTHOR) if meta["kind"] == "post" else None
    topic = meta.get("topic") if meta["kind"] == "help" else None

    return {
        "kind": meta["kind"], "title": meta["title"], "body": body, "summary": summary,
        "author": author, "topic": topic,
        "published_title": meta["title"] if live else None,
        "published_body": body if live else None,
        "published_summary": summary if live else None,
        "published_author": author if live else None,
        "published_topic": topic if live else None,
        "published_at": now if live else None,
    }


def published_post(meta: dict[str, str], body: str, now) -> dict:
    """The later batches: blog posts, published at once."""
    if meta["kind"] != "post":
        raise ValueError(f"{meta['slug']} is not a blog post.")

    summary = meta.get("summary")
    author = meta.get("author", DEFAULT_AUTHOR)
    return {
        "kind": "post", "title": meta["title"], "body": body, "summary": summary, "author": author,
        "published_title": meta["title"], "published_body": body, "published_summary": summary,
        "published_author": author, "published_at": now,
    }


BATCHES = (
    ("site-pages", starter_page),
    ("site-pages-2026-11", published_post),
    ("site-pages-2026-11-b", published_post),
)


def load(apps, schema_editor):
    # Not in the test database: tests start from an empty site, and any test
    # that empties the tables would take these pages away from the tests
    # after it, so their being there would depend on test order.
    # LoadingTheStarterPages in tests/test_starter_content.py runs
    # load_pages itself.
    if settings.TESTING:
        return

    load_pages(apps.get_model("school", "SitePage"))


def load_pages(SitePage) -> int:
    """Insert the pages whose address is free; how many were inserted."""
    now = timezone.now()
    inserted = 0

    for folder, build in BATCHES:
        for file in sorted((CONTENT / folder).glob("*.md")):
            meta, body = read(file)
            if SitePage.objects.filter(slug=meta["slug"]).exists():
                continue

            SitePage.objects.create(slug=meta["slug"], created_at=now, updated_at=now, **build(meta, body, now))
            inserted += 1

    return inserted


class Migration(migrations.Migration):

    dependencies = [("school", "0001_baseline")]

    operations = [migrations.RunPython(load, migrations.RunPython.noop)]
