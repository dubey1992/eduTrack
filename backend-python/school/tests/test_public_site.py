"""The public website as plain HTML (docs/seo.md, S2).

Search engines cannot read the Flutter app's canvas, so the homepage and
every published Website Page are written out as HTML into the web root, and
rewritten whenever either is published. These cover what is written, the
links in it, the page-text conversion, and the publish hooks.
"""

from __future__ import annotations

import ast
import io
import json
import re
import tempfile
from pathlib import Path
from urllib.parse import unquote
from unittest import mock

from django.core.cache import cache
from django.core.management import call_command
from django.utils import timezone
from django.core.management.base import CommandError
from django.template.loader import render_to_string
from django.test import SimpleTestCase, TestCase, override_settings
from rest_framework.test import APIClient

from school import factories, marketing_copy, module_pages, public_site, site_markup, tokens
from school.enums import UserRole
from school.models import MarketingContent, SitePage

DART_DEFAULTS = Path(__file__).resolve().parents[3] / "frontend" / "lib" / "features" / "marketing" / "data" / "marketing_defaults.dart"


def dart_map(source: str, name: str):
    """A const map literal from the Dart file, read as Python: the two
    languages write these strings and maps the same way."""
    start = source.index("{", source.index(">", source.index(f"const {name} =")))
    depth = 0

    for end in range(start, len(source)):
        depth += {"{": 1, "}": -1}.get(source[end], 0)
        if depth == 0:
            break

    return ast.literal_eval(re.sub(r"^\s*//.*$", "", source[start : end + 1], flags=re.M))


class TheCopyMatchesTheApps(SimpleTestCase):
    def test_the_server_says_exactly_what_the_app_says(self):
        source = DART_DEFAULTS.read_text(encoding="utf-8")

        self.assertEqual(dart_map(source, "marketingDefaults"), marketing_copy.TEXT)
        self.assertEqual(dart_map(source, "marketingListDefaults"), marketing_copy.LISTS)

    def test_a_blank_override_or_an_empty_list_means_the_default(self):
        words = marketing_copy.Words({"hero.headline": "  ", "features.items": [], "hero.body": "Ours."})

        self.assertEqual(marketing_copy.TEXT["hero.headline"], words.text("hero.headline"))
        self.assertEqual(marketing_copy.LISTS["features.items"], words.list("features.items"))
        self.assertEqual("Ours.", words.text("hero.body"))


class PageText(SimpleTestCase):
    def test_headings_lists_dividers_and_paragraphs(self):
        html = site_markup.to_html(
            "# Who we are\nA team.\nIn Pune.\n\n- one\n* two\n\n1. first\n2. second\n---\n### Small"
        )

        self.assertEqual(
            "<h2>Who we are</h2>\n<p>A team.<br>\nIn Pune.</p>\n<ul><li>one</li><li>two</li></ul>\n"
            "<ol><li>first</li><li>second</li></ol>\n<hr>\n<h4>Small</h4>",
            html,
        )

    def test_bold_and_links(self):
        html = site_markup.inline("**Read** the [privacy policy](/privacy) or [mail us](mailto:a@b.co)")

        self.assertEqual(
            '<strong>Read</strong> the <a href="/privacy">privacy policy</a> or <a href="mailto:a@b.co">mail us</a>',
            html,
        )

    def test_another_site_opens_in_a_new_tab_and_ours_does_not(self):
        self.assertIn('rel="noopener" target="_blank"', site_markup.inline("[x](https://example.com)"))
        self.assertNotIn("target", site_markup.inline("[x](https://school365ai.com/about)"))

    def test_typed_markup_is_only_ever_words(self):
        html = site_markup.to_html('<script>alert(1)</script> & "quotes"')

        self.assertEqual("<p>&lt;script&gt;alert(1)&lt;/script&gt; &amp; &quot;quotes&quot;</p>", html)

    def test_a_link_that_would_not_pass_now_is_left_as_its_words(self):
        self.assertEqual("click", site_markup.inline("[click](javascript:void)"))

    def test_a_quote_in_an_address_cannot_break_out_of_it(self):
        html = site_markup.inline('[x](https://example.com/a"onmouseover="b)')

        self.assertNotIn('"onmouseover', html)


class Links(SimpleTestCase):
    LIVE = {"about", "privacy", "contact"}

    def test_each_kind_of_address_goes_where_it_belongs_here(self):
        cases = {
            "/login": "/app/#/login",
            "https://school365ai.com/features": "/#features",
            "/contact": "/contact",
            "/about": "/about",
            "https://www.school365ai.com/privacy": "/privacy",
            "https://school365ai.com/": "/",
            "https://example.com/x": "https://example.com/x",
            "mailto:hello@school365ai.com": "mailto:hello@school365ai.com",
        }

        for url, expected in cases.items():
            with self.subTest(url=url):
                self.assertEqual(expected, public_site.href(url, self.LIVE))

    def test_a_link_to_an_unpublished_page_leads_nowhere_and_the_rest_do(self):
        self.assertFalse(public_site.leads_somewhere("https://school365ai.com/careers", self.LIVE))
        self.assertFalse(public_site.leads_somewhere("/terms", self.LIVE))

        for url in ("/about", "/login", "https://school365ai.com/features", "https://example.com/careers", None):
            with self.subTest(url=url):
                self.assertTrue(public_site.leads_somewhere(url, self.LIVE))

    def test_a_search_snippet_is_plain_words_cut_at_a_word(self):
        body = "# Hello\nWe run **schools** - see [our page](/about).\n" + "word " * 60

        snippet = public_site.summary(body)

        self.assertTrue(snippet.startswith("Hello We run schools - see our page."))
        self.assertLessEqual(len(snippet), 158)
        self.assertTrue(snippet.endswith("..."))


class Building(TestCase):
    def setUp(self):
        cache.clear()
        self.root = Path(tempfile.mkdtemp())

    def build(self, server_files=False):
        return public_site.build(self.root, server_files=server_files)

    def read(self, name: str) -> str:
        return (self.root / name).read_text(encoding="utf-8")

    def test_every_file_is_written(self):
        written = self.build()

        for name in ("index.html", "404.html", "sitemap.xml", "robots.txt", "site/site.css", "site/site.js",
                     "site/hero-app.jpg", "favicon.png", "og-image.png", "site/pages/about.html",
                     "site/pages/privacy.html"):
            with self.subTest(name=name):
                self.assertIn(name, written)
                self.assertTrue((self.root / name).exists())

        self.assertNotIn(".htaccess", written)
        self.assertFalse((self.root / "site/pages/terms.html").exists())

    def test_the_icons_come_at_sizes_google_shows_in_search_results(self):
        # Google uses a favicon only at a square multiple of 48px, and
        # crawlers ask for /favicon.ico whether or not a page names it.
        from PIL import Image

        self.build()
        home = self.read("index.html")

        for name, size in (("favicon-48.png", 48), ("favicon-192.png", 192), ("apple-touch-icon.png", 180)):
            with self.subTest(name=name):
                self.assertEqual(Image.open(self.root / name).size, (size, size))
        self.assertEqual((self.root / "favicon.ico").read_bytes()[:4], bytes([0, 0, 1, 0]))  # an .ico
        self.assertIn('<link rel="icon" href="/favicon.ico" sizes="48x48">', home)
        self.assertIn('<link rel="icon" type="image/png" sizes="192x192" href="/favicon-192.png">', home)
        self.assertIn('<link rel="apple-touch-icon" href="/apple-touch-icon.png">', home)

    def test_the_htaccess_only_from_the_deploy_command(self):
        self.assertIn(".htaccess", self.build(server_files=True))
        self.assertIn("ErrorDocument 404 /404.html", self.read(".htaccess"))

    def test_the_homepage_is_readable_text_with_what_was_published(self):
        MarketingContent.objects.create(document={"hero.headline": "Schools, <run> better"})

        self.build()
        home = self.read("index.html")

        self.assertIn("<h1>Schools, &lt;run&gt; better</h1>", home)
        self.assertIn("Everything your school needs to stay in sync.", home)
        self.assertIn('<link rel="canonical" href="https://school365ai.com/">', home)
        self.assertRegex(home, r'<script src="/site/site\.js\?v=[0-9a-f]{10}"></script>')
        self.assertNotIn("<script>", home)

    def test_the_styles_and_script_carry_a_fingerprint_that_changes_with_them(self):
        # Browsers keep /site/ files for a week: a changed stylesheet needs a
        # new address, or returning visitors get new pages with old styles.
        self.build()
        version = public_site.asset_version()

        self.assertIn(f'href="/site/site.css?v={version}"', self.read("index.html"))
        self.assertIn(f'src="/site/site.js?v={version}"', self.read("index.html"))

        with mock.patch.object(Path, "read_bytes", side_effect=[b"a {}", b"js"]):
            self.assertNotEqual(public_site.asset_version(), version)

    def test_every_page_offers_a_demo_on_whatsapp(self):
        self.build()
        expected = "https://wa.me/919205313831?text="

        for name in ("index.html", "404.html", "site/pages/about.html"):
            with self.subTest(name=name):
                page = self.read(name)
                self.assertIn(f'<a class="wa-float" href="{expected}', page)
                self.assertIn('target="_blank" rel="noopener"', page)
                self.assertIn("Book a free live demo", page)
                self.assertIn("+91-9205313831", page)

    def test_the_whatsapp_message_is_a_ready_demo_request(self):
        link = public_site.whatsapp_demo()["href"]
        message = unquote(link.split("?text=", 1)[1])

        self.assertTrue(link.startswith("https://wa.me/919205313831?text="))
        self.assertIn("free live demo of School365ai", message)
        self.assertIn("School name:", message)
        self.assertNotIn(" ", link)  # spaces and line breaks are encoded

    def test_the_demo_form_and_the_hero_point_to_whatsapp_too(self):
        self.build()
        home = self.read("index.html")

        self.assertIn('<a class="wa-inline" href="https://wa.me/919205313831?text=', home)
        self.assertIn("Rather chat? Book it on WhatsApp.", home)
        self.assertIn('<p class="wa-line"><a href="https://wa.me/919205313831?text=', home)

    def test_the_hero_shows_a_screenshot_of_the_app(self):
        self.build()
        home = self.read("index.html")

        self.assertIn('<img src="/site/hero-app.jpg?v=5" width="1600" height="1000"', home)
        self.assertIn('alt="The School365ai app:', home)
        self.assertEqual((self.root / "site/hero-app.jpg").read_bytes()[:3], b"\xff\xd8\xff")  # a JPEG

    def test_its_buttons_open_the_app_and_dead_footer_links_are_left_out(self):
        self.build()
        home = self.read("index.html")

        # The two forms open on the page itself, never in the app.
        self.assertIn('href="#request-a-demo"', home)
        self.assertIn('href="#join-early-access"', home)
        self.assertNotIn("?open=", home)
        self.assertIn('<dialog class="form-dialog" id="request-a-demo"', home)
        self.assertIn('<dialog class="form-dialog" id="join-early-access"', home)
        self.assertIn('data-api="https://api.school365ai.com/api/v1"', home)
        self.assertIn('href="/app/#/login"', home)
        self.assertIn(">About Us</a>", home)
        self.assertNotIn("Careers", home)
        self.assertNotIn("Help Center", home)
        # Promises the plain page does not make: a newsletter that stores
        # nothing, and a video that does not exist.
        self.assertNotIn("Stay Updated", home)
        self.assertNotIn("Watch Video", home)

    def test_every_page_carries_the_forms_with_the_fields_the_api_wants(self):
        self.build()

        for name in ("index.html", "site/pages/about.html", "404.html"):
            with self.subTest(name=name):
                page = self.read(name)
                self.assertIn('data-endpoint="/demo-requests"', page)
                self.assertIn('data-endpoint="/early-access"', page)

        home = self.read("index.html")
        for field in ("contact_name", "school_name", "email", "phone", "country", "preferred_date", "preferred_time"):
            self.assertIn(f'id="demo-{field}"', home)
        for field in ("school_name", "contact_name", "email", "phone", "city", "country", "current_software"):
            self.assertIn(f'id="join-{field}"', home)

    def test_no_template_comment_reaches_a_page(self):
        """A {# #} comment spanning lines is printed by Django as text; one
        was, at the foot of every page, until 2026-10-31."""
        self.build()

        for name in ("index.html", "site/pages/about.html", "404.html"):
            with self.subTest(name=name):
                page = self.read(name)
                self.assertNotIn("{#", page)
                self.assertNotIn("{%", page)

    def test_the_homepage_names_the_two_apps_that_exist(self):
        self.build()
        home = self.read("index.html")

        self.assertIn("<h3>School365ai</h3>", home)
        self.assertIn("<h3>School365ai Driver</h3>", home)
        self.assertNotIn("parents, teachers, students", home)

    def test_the_web_root_lets_the_forms_reach_the_api_and_sends_www_away(self):
        htaccess = (public_site.ASSETS / "htaccess").read_text(encoding="utf-8")

        self.assertIn("connect-src 'self' https://api.school365ai.com;", htaccess)
        self.assertIn(r"RewriteCond %{HTTP_HOST} ^www\.(.+)$ [NC]", htaccess)

    def test_a_page_reads_its_published_text_not_its_draft(self):
        self.build()
        privacy = self.read("site/pages/privacy.html")

        self.assertIn("<h1>Privacy Policy</h1>", privacy)
        self.assertIn('<link rel="canonical" href="https://school365ai.com/privacy">', privacy)
        self.assertIn("<title>Privacy Policy - School365ai</title>", privacy)

    def test_a_page_no_longer_published_stops_answering(self):
        (self.root / "site/pages").mkdir(parents=True)
        (self.root / "site/pages/old-news.html").write_text("gone")

        self.build()

        self.assertFalse((self.root / "site/pages/old-news.html").exists())

    def test_the_sitemap_lists_the_homepage_and_each_page_and_robots_points_at_it(self):
        self.build()
        sitemap = self.read("sitemap.xml")

        self.assertIn("<loc>https://school365ai.com/</loc>", sitemap)
        self.assertIn("<loc>https://school365ai.com/about</loc>", sitemap)
        self.assertNotIn("/terms", sitemap)
        self.assertIn("Disallow: /app/", self.read("robots.txt"))
        self.assertIn("Sitemap: https://school365ai.com/sitemap.xml", self.read("robots.txt"))

    def test_the_not_found_page_is_never_indexed(self):
        self.build()

        self.assertIn('<meta name="robots" content="noindex">', self.read("404.html"))


class Publishing(TestCase):
    """Publishing rewrites the files at once; failing to never undoes it."""

    def setUp(self):
        cache.clear()
        self.root = Path(tempfile.mkdtemp())
        self.settings_override = override_settings(PUBLIC_SITE_DIR=str(self.root))
        self.settings_override.enable()
        self.addCleanup(self.settings_override.disable)
        self.client = APIClient()
        self.client.credentials(
            HTTP_AUTHORIZATION="Bearer " + tokens.issue(factories.UserFactory(school=None, role=UserRole.SUPER_ADMIN))
        )

    def test_publishing_a_page_writes_it_and_deleting_it_takes_it_away(self):
        self.client.post("/api/v1/site-pages", {"slug": "careers", "title": "Careers", "body": "Join us."}, format="json")

        response = self.client.post("/api/v1/site-pages/careers/publish")

        self.assertEqual(200, response.status_code)
        self.assertIsNone(response.data["website_problem"])
        self.assertIn("Join us.", (self.root / "site/pages/careers.html").read_text(encoding="utf-8"))

        self.client.delete("/api/v1/site-pages/careers")

        self.assertFalse((self.root / "site/pages/careers.html").exists())

    def test_publishing_the_homepage_rewrites_it(self):
        self.client.put("/api/v1/marketing-content/draft", {"document": {"hero.headline": "A new headline"}}, format="json")

        response = self.client.post("/api/v1/marketing-content/publish")

        self.assertEqual(200, response.status_code, response.data)
        self.assertIn("A new headline", (self.root / "index.html").read_text(encoding="utf-8"))

    def test_a_failure_to_write_is_reported_and_the_publish_still_stands(self):
        self.client.post("/api/v1/site-pages", {"slug": "careers", "title": "Careers", "body": "Join us."}, format="json")

        with mock.patch("school.public_site.build", side_effect=OSError("disk full")):
            response = self.client.post("/api/v1/site-pages/careers/publish")

        self.assertEqual(200, response.status_code)
        self.assertEqual("The website pages could not be updated: disk full", response.data["website_problem"])
        self.assertTrue(response.data["is_live"])

    @override_settings(PUBLIC_SITE_DIR="")
    def test_nothing_is_written_where_no_directory_is_set(self):
        self.assertIsNone(public_site.rebuild())
        self.assertEqual([], list(self.root.iterdir()))


class TheCommand(TestCase):
    def test_it_writes_the_site_and_its_htaccess(self):
        root = Path(tempfile.mkdtemp())

        call_command("build_public_site", "--to", str(root), stdout=io.StringIO())

        self.assertTrue((root / "index.html").exists())
        self.assertTrue((root / ".htaccess").exists())

    @override_settings(PUBLIC_SITE_DIR="")
    def test_with_nowhere_to_write_it_refuses_unless_asked_to_skip(self):
        with self.assertRaises(CommandError):
            call_command("build_public_site", stdout=io.StringIO())

        out = io.StringIO()
        call_command("build_public_site", "--if-configured", stdout=out)

        self.assertIn("not written", out.getvalue())


class ModulePages(TestCase):
    """One page per part of the product (docs/seo.md, S3)."""

    def setUp(self):
        cache.clear()
        self.root = Path(tempfile.mkdtemp())
        public_site.build(self.root)

    def read(self, name: str) -> str:
        return (self.root / name).read_text(encoding="utf-8")

    def test_each_is_written_at_its_own_address_and_in_the_sitemap(self):
        sitemap = self.read("sitemap.xml")

        for module in module_pages.MODULES:
            with self.subTest(slug=module.slug):
                page = self.read(f"site/pages/{module.slug}.html")
                self.assertIn(f"<h1>{module.title}</h1>", page)
                self.assertIn(f'<link rel="canonical" href="https://school365ai.com/{module.slug}">', page)
                self.assertIn(f"<loc>https://school365ai.com/{module.slug}</loc>", sitemap)

    def test_a_module_page_invites_a_demo_and_links_to_the_others_not_itself(self):
        page = self.read("site/pages/school-attendance-software.html")

        self.assertIn("See it with your own school", page)
        self.assertIn('href="#request-a-demo"', page)
        self.assertIn('href="/school-fee-management-software"', page)
        self.assertNotIn('class="card module-card" href="/school-attendance-software"', page)

    def test_an_ordinary_page_does_not(self):
        self.assertNotIn("See it with your own school", self.read("site/pages/about.html"))

    def test_the_homepage_shows_nine_modules_and_a_way_to_all_of_them(self):
        home = self.read("index.html")
        cards = re.findall(r'class="card feature-card[^"]*" href="(/[a-z0-9-]+)"', home)

        self.assertEqual([f"/{module.slug}" for module in module_pages.MODULES[:9]], cards)
        self.assertIn(
            f'<a class="button outline" href="/school-management-features">See all {len(module_pages.MODULES)} features',
            home,
        )

    def test_the_features_page_lists_every_module_and_is_in_the_sitemap(self):
        page = self.read("site/pages/school-management-features.html")
        cards = re.findall(r'class="card feature-card module-card[^"]*" href="(/[a-z0-9-]+)"', page)

        self.assertIn("<h1>Everything School365ai does</h1>", page)
        # Grouped by the part of the school day, every one of them once.
        self.assertEqual(sorted(f"/{module.slug}" for module in module_pages.MODULES), sorted(cards))
        self.assertIn("Students and academics", page)
        self.assertIn('<link rel="canonical" href="https://school365ai.com/school-management-features">', page)
        self.assertIn("<loc>https://school365ai.com/school-management-features</loc>", self.read("sitemap.xml"))

    def test_a_rebuild_keeps_the_features_page(self):
        public_site.build(self.root)

        self.assertTrue((self.root / "site/pages/school-management-features.html").exists())

    def test_each_snippet_is_plain_words_from_its_first_paragraph_and_fits_a_search_result(self):
        for module in module_pages.MODULES:
            with self.subTest(slug=module.slug):
                snippet = public_site.summary(module.body)
                first = public_site.summary(module.body.split("\n\n")[0])
                self.assertEqual(first[:100], snippet[:100])
                self.assertNotIn("*", snippet)
                self.assertTrue(80 <= len(snippet) <= 158, snippet)

    def test_the_pages_promise_nothing_the_product_does_not_do(self):
        """The research behind them (2026-10-31): no parent or student app,
        no iPhone app, no online fee payment, no exams, nothing "AI"."""
        for module in module_pages.MODULES:
            text = module.body.lower()
            with self.subTest(slug=module.slug):
                # (Saying plainly what it does not do - "families do not pay
                # online through it" - is fine; claiming it is not.)
                for claim in ("parent app", "student app", "ai-powered", "artificial intelligence",
                              "payment gateway", "app store", "ios app", "iphone app."):
                    self.assertNotIn(claim, text)



LD_JSON = re.compile(r'<script type="application/ld\+json">(.*?)</script>', re.S)


class EveryPageIsFoundAndHasOneAddress(TestCase):
    """What Search Console reported on 2026-11-10 (docs/seo.md): pages linked
    from nowhere but the features page, an old address redirecting to a
    homepage section, and the same page answering at several addresses."""

    def setUp(self):
        cache.clear()
        self.root = Path(tempfile.mkdtemp())
        public_site.build(self.root, server_files=True)

    def read(self, name: str) -> str:
        return (self.root / name).read_text(encoding="utf-8")

    def test_every_page_links_every_product_page_from_its_footer(self):
        for name in ("index.html", "site/pages/about.html", "404.html"):
            footer = self.read(name).split("<footer", 1)[1]
            for module in module_pages.MODULES:
                with self.subTest(page=name, module=module.slug):
                    self.assertIn(f'href="/{module.slug}"', footer)

    def test_the_features_link_goes_to_the_features_page(self):
        nav = self.read("site/pages/about.html").split('aria-label="Main"', 1)[1].split("</nav>", 1)[0]

        self.assertIn('href="/school-management-features"', nav)
        self.assertNotIn('href="/#features"', nav)

    def test_the_old_addresses_go_to_pages_not_homepage_sections(self):
        rules = self.read(".htaccess")

        self.assertIn("RewriteRule ^features/?$ /school-management-features [R=301,L]", rules)
        self.assertIn("RewriteRule ^mobile-app/?$ /school-staff-and-driver-apps [R=301,L]", rules)
        self.assertNotIn("^(features|for-schools|mobile-app)/?$ /#$1", rules)

    def test_one_address_per_page(self):
        rules = self.read(".htaccess")

        for rule in (r"RewriteRule ^index\.html$ / [R=301,L]", "RewriteRule ^(.+)/$ /$1 [R=301,L]",
                     r"\s/site/pages/([a-z0-9-]+)\.html[\s?]"):
            with self.subTest(rule=rule):
                self.assertIn(rule, rules)


class NoPageIsLeftAlone(SimpleTestCase):
    """The rules behind what the full crawl of 2026-11-10 checked: every
    post and article linked from others, and titles a result can show."""

    def pages(self, n, topic=None):
        return [public_site.PublicPage(f"p{i}", f"Page {i}", "", None, kind="help", topic=topic or f"t{i}")
                for i in range(n)]

    def test_every_post_is_someone_elses_next_three(self):
        posts = self.pages(6)
        linked = {other.slug for post in posts for other in public_site.neighbours(posts, post)}

        self.assertEqual({post.slug for post in posts}, linked)
        self.assertNotIn(posts[0], public_site.neighbours(posts, posts[0]))

    def test_every_article_is_linked_from_another_even_in_a_crowded_topic(self):
        articles = self.pages(5, topic="same") + self.pages(3)
        articles = [public_site.PublicPage(f"a{i}", f"Article {i}", "", None, kind="help", topic=a.topic)
                    for i, a in enumerate(articles)]
        linked = {other.slug for article in articles for other in public_site.related_articles(article, articles)}

        self.assertEqual({article.slug for article in articles}, linked)
        for article in articles:
            self.assertEqual(3, len(public_site.related_articles(article, articles)))

    def test_a_long_title_drops_the_brand_rather_than_being_cut(self):
        self.assertEqual("Fees - School365ai", public_site.titled("Fees"))
        long = "Spotting students who are slipping, before the report card"
        self.assertEqual(long, public_site.titled(long))

    def test_a_written_summary_is_kept_to_a_snippet(self):
        # One sentence of 80 words, longer than any description should be:
        # cut at a word, the only case that is ever cut.
        self.assertLessEqual(len(public_site.snippet("word " * 80)), public_site.SNIPPET_LIMIT + 1)


class TheSiteDesign(TestCase):
    """The redesign of 2026-11-14 (school365ai_alternative_b_warm_editorial.html):
    what it must keep doing, and what it must never claim."""

    def setUp(self):
        cache.clear()
        self.root = Path(tempfile.mkdtemp())
        public_site.build(self.root)

    def read(self, name: str) -> str:
        return (self.root / name).read_text(encoding="utf-8")

    def test_cards_and_the_footer_use_the_short_names_but_the_page_keeps_the_long_one(self):
        home = self.read("index.html")
        page = self.read("site/pages/school-fee-management-software.html")

        self.assertIn("<h3>Fees</h3>", home)
        self.assertNotIn("<h3>School Fee Management Software</h3>", home)
        self.assertIn('<a href="/school-fee-management-software">Fees</a>', home)
        self.assertIn("<h1>School Fee Management Software</h1>", page)

    def test_the_footer_lists_the_features_page_once_from_its_heading(self):
        # 2026-11-21: the Features heading is the link to the features page,
        # so no column repeats it; the product pages sit in two short columns.
        footer = self.read("index.html").split("<footer", 1)[1]

        self.assertIn('<p class="footer-title"><a href="/school-management-features">Features</a></p>', footer)
        self.assertEqual(1, footer.count('href="/school-management-features"'))
        self.assertIn('class="footer-links two-up"', footer)

    def test_terms_shows_once_in_the_footer(self):
        footer = self.read("index.html").split("<footer", 1)[1]

        self.assertLessEqual(footer.count('href="/terms"'), 1)

    def test_the_footer_base_has_no_privacy_or_contact_link(self):
        base = self.read("index.html").split('class="wrap footer-base"', 1)[1]

        self.assertNotIn(">Privacy<", base)
        self.assertNotIn(">Contact<", base)

    def test_the_role_tabs_have_a_panel_each_and_one_shows(self):
        home = self.read("index.html")
        tabs = re.findall(r'role="tab" id="role-tab-([a-z]+)"', home)
        panels = re.findall(r'role="tabpanel" id="role-([a-z]+)"[^>]*?(hidden)?>', home)

        self.assertEqual(["leaders", "teachers", "office", "transport"], tabs)
        self.assertEqual([("leaders", ""), ("teachers", "hidden"), ("office", "hidden"), ("transport", "hidden")],
                         panels)

    def test_the_homepage_makes_no_claim_it_cannot_show(self):
        home = self.read("index.html")

        for invented in ("Trusted by", "testimonial", "certified", "ISO"):
            self.assertNotIn(invented, home)
        # What is not built yet says so.
        self.assertIn("Ideas we are exploring, not yet available", home)

    def test_the_figures_band_says_its_numbers_are_targets(self):
        # Back at the owner's request (2026-11-21): the school and student
        # figures are aims, never totals, and the band says so.
        home = self.read("index.html")

        self.assertIn("<strong>500+</strong><span>Schools (Target)</span>", home)
        self.assertIn("<strong>1M+</strong><span>Students (Target)</span>", home)
        self.assertIn("School and student figures are targets, not current totals.", home)

    def test_every_page_has_the_bar_the_menu_and_both_forms(self):
        for name in ("index.html", "site/pages/about.html", "404.html"):
            with self.subTest(page=name):
                page = self.read(name)
                self.assertIn('aria-controls="product-menu"', page)
                self.assertIn('id="mobile-menu"', page)
                self.assertIn('id="request-a-demo"', page)
                self.assertIn('id="join-early-access"', page)
                self.assertIn('href="#request-a-demo">Book a demo</a>', page)

    def test_a_headline_splits_into_two_lines(self):
        self.assertEqual({"first": "One platform.", "second": "Every school day."},
                         public_site.split_headline("One platform. Every school day."))
        self.assertEqual({"first": "Run your school", "second": "smarter."},
                         public_site.split_headline("Run your school\nsmarter."))
        self.assertEqual({"first": "Run Your School Smarter, Together.", "second": ""},
                         public_site.split_headline("Run Your School Smarter, Together."))

    def test_required_fields_are_marked(self):
        home = self.read("index.html")

        self.assertIn('<span class="caption">Email <span class="required" aria-hidden="true">*</span></span>', home)
        self.assertIn("are required.", home)


class StructuredData(TestCase):
    """What search engines read beside each page (docs/seo.md, S4)."""

    def setUp(self):
        cache.clear()
        self.root = Path(tempfile.mkdtemp())

    def blocks(self, name: str) -> list[dict]:
        public_site.build(self.root)
        html = (self.root / name).read_text(encoding="utf-8")

        return [json.loads(raw) for raw in LD_JSON.findall(html)]

    def test_the_homepage_says_who_publishes_it_and_what_the_product_is(self):
        blocks = {block["@type"]: block for block in self.blocks("index.html")}

        self.assertEqual({"Organization", "WebSite", "SoftwareApplication", "FAQPage"}, set(blocks))
        self.assertEqual("https://school365ai.com/logo.png", blocks["Organization"]["logo"])
        self.assertEqual("Web, Android", blocks["SoftwareApplication"]["operatingSystem"])
        self.assertTrue((self.root / "logo.png").exists())

    def test_nothing_is_claimed_that_is_not_true(self):
        """No ratings, reviews or prices: there are none to report, and
        made-up ones are both false and penalised."""
        for name in ("index.html", "site/pages/school-attendance-software.html"):
            text = json.dumps(self.blocks(name))
            for invented in ("aggregateRating", "review", "offers", "price"):
                self.assertNotIn(invented, text, name)

    def test_every_page_has_its_place_in_the_site(self):
        crumbs = next(b for b in self.blocks("site/pages/about.html") if b["@type"] == "BreadcrumbList")

        self.assertEqual(
            [("Home", "https://school365ai.com/"), ("About Us", "https://school365ai.com/about")],
            [(item["name"], item["item"]) for item in crumbs["itemListElement"]],
        )

    def test_a_module_pages_questions_are_the_ones_it_shows(self):
        page = (self.root / "site/pages/school-bus-tracking-software.html")
        faq = next(b for b in self.blocks("site/pages/school-bus-tracking-software.html") if b["@type"] == "FAQPage")
        html = page.read_text(encoding="utf-8")

        questions = [entry["name"] for entry in faq["mainEntity"]]
        self.assertEqual(3, len(questions))
        self.assertIn("Can parents track the school bus live?", questions)
        for question in questions:
            self.assertIn(f"<h4>{question}</h4>", html)

    def test_every_module_page_carries_its_questions(self):
        for module in module_pages.MODULES:
            with self.subTest(slug=module.slug):
                pairs = public_site.faq_pairs(module.body)
                self.assertEqual(3, len(pairs))
                self.assertTrue(all(question.endswith("?") and answer for question, answer in pairs))

    def test_a_page_without_questions_has_no_faq(self):
        self.assertNotIn("FAQPage", [b["@type"] for b in self.blocks("site/pages/privacy.html")])

    def test_typed_text_cannot_end_the_block_early(self):
        SitePage.objects.create(
            slug="help", title="Help", body="", published_title="Help",
            published_body="## Questions\n\n### Is </script><script>alert(1)</script> safe?\nYes.",
            published_at=timezone.now(), created_at=timezone.now(), updated_at=timezone.now(),
        )

        html = public_site.build(self.root) and (self.root / "site/pages/help.html").read_text(encoding="utf-8")
        block = LD_JSON.findall(html)

        self.assertNotIn("<script>alert", html)
        faq = next(json.loads(raw) for raw in block if "FAQPage" in raw)
        self.assertEqual("Is </script><script>alert(1)</script> safe?", faq["mainEntity"][0]["name"])


class FindingTheQuestions(SimpleTestCase):
    def test_questions_and_answers_under_the_heading_and_nowhere_else(self):
        body = (
            "Intro.\n\n### Not a question here\nNot an answer.\n\n"
            "## Frequently asked questions\n\n### Does it **work**?\nYes - see [the page](/about).\n"
            "It does.\n\n### Empty?\n\n## After\n\n### Also not\nNo."
        )

        self.assertEqual([("Does it work?", "Yes - see the page. It does.")], public_site.faq_pairs(body))

    def test_faq_and_questions_are_the_same_heading(self):
        for heading in ("## FAQ", "## FAQs", "## Questions", "## frequently asked questions"):
            with self.subTest(heading=heading):
                self.assertEqual(1, len(public_site.faq_pairs(f"{heading}\n### Why?\nBecause.")))


class TheContactPage(TestCase):
    """How to reach School365ai (2026-10-31): its own page, and the same
    details as the Organization's contact point in the structured data."""

    def setUp(self):
        cache.clear()
        self.root = Path(tempfile.mkdtemp())
        public_site.build(self.root, server_files=True)

    def test_it_is_a_page_with_the_phone_whatsapp_email_and_office(self):
        page = (self.root / "site/pages/contact.html").read_text(encoding="utf-8")

        self.assertIn("<h1>Contact Us</h1>", page)
        self.assertIn('<a href="tel:+919205313831">+91-9205313831</a>', page)
        self.assertIn('href="https://wa.me/919205313831"', page)
        self.assertIn('<a href="mailto:support@school365ai.com">support@school365ai.com</a>', page)
        self.assertIn("NextWebGen Infotech Private Limited", page)
        self.assertIn("Gurgaon, Haryana 122002", page)

    def test_the_bar_links_to_it_and_the_web_server_no_longer_sends_it_to_the_homepage(self):
        home = (self.root / "index.html").read_text(encoding="utf-8")

        self.assertIn('<a href="/contact">Contact</a>', home)
        self.assertNotIn("contact)/?$", (self.root / ".htaccess").read_text(encoding="utf-8"))

    def test_the_organization_says_how_to_reach_it(self):
        home = (self.root / "index.html").read_text(encoding="utf-8")
        blocks = [json.loads(raw) for raw in re.findall(r'<script type="application/ld\+json">(.*?)</script>', home, re.S)]
        organization = next(block for block in blocks if block["@type"] == "Organization")

        self.assertEqual(
            ("support@school365ai.com", "+91-9205313831", "customer support", "IN"),
            (organization["email"], organization["telephone"], organization["contactPoint"]["contactType"],
             organization["address"]["addressCountry"]),
        )


class TheLinksIntoTheFamilyApp(TestCase):
    """school365ai.com/f/<screen> (docs/mobile-apps-review.md, 6.5): the page
    a phone without the app reads, and the file that lets the app open them."""

    def setUp(self):
        cache.clear()
        self.root = Path(tempfile.mkdtemp())

    def test_the_page_is_written_and_kept_out_of_search(self):
        public_site.build(self.root, server_files=True)

        page = (self.root / "f" / "index.html").read_text(encoding="utf-8")
        self.assertIn("Open this in the Family app", page)
        self.assertIn('<meta name="robots" content="noindex">', page)
        self.assertIn("RewriteRule ^f/[a-z-]+/?$ /f/index.html [L]", (self.root / ".htaccess").read_text(encoding="utf-8"))

    def test_no_fingerprints_yet_lists_no_app(self):
        public_site.build(self.root)

        self.assertEqual([], json.loads((self.root / ".well-known" / "assetlinks.json").read_text(encoding="utf-8")))

    def test_the_fingerprints_set_name_the_family_app(self):
        with self.settings(FAMILY_APP_LINK_FINGERPRINTS=["AA:BB"]):
            public_site.build(self.root)

        links = json.loads((self.root / ".well-known" / "assetlinks.json").read_text(encoding="utf-8"))
        self.assertEqual(
            ("com.school365ai.family", ["AA:BB"]),
            (links[0]["target"]["package_name"], links[0]["target"]["sha256_cert_fingerprints"]),
        )


class NoTemplateCommentShows(SimpleTestCase):
    """Django's {# #} ends at the line: one that runs onto a second line is
    printed as page text (found on every product page, 2026-11-19). Longer
    notes use {% comment %}."""

    def test_no_template_has_a_comment_that_runs_onto_a_second_line(self):
        root = Path(__file__).resolve().parent.parent / "templates"
        broken = [
            f"{path.relative_to(root)}:{number}"
            for path in root.rglob("*.html")
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1)
            if "{#" in line and "#}" not in line.split("{#", 1)[1]
        ]

        self.assertEqual([], broken)

    def test_a_product_page_with_further_reading_shows_no_template_text(self):
        html = render_to_string(
            "public_site/page.html",
            {"further_posts": [{"title": "A post", "url": "/blog/a-post"}], "further_articles": [], "words": {}},
        )

        self.assertNotIn("{#", html)
        self.assertNotIn("docs/seo.md", html)

