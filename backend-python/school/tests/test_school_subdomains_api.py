"""Each school's own address, <subdomain>.school365ai.com (docs/multi-tenant.md, T1).

What has to hold:

- **One address per tenant.** A standalone school or a group's parent has
  exactly one; a branch has none, because it is reached through its group's
  (D4). Becoming a branch clears it in the same save; leaving a group gives
  one back.
- **Two schools never share one**, whatever the case it was typed in, since
  DNS does not care about case.
- **Only a Super Admin names addresses** - writing one, and asking whether
  one is free, which would otherwise list the schools on the platform.
"""

import importlib

from django.apps import apps
from django.core.cache import cache
from django.test import SimpleTestCase, TestCase, override_settings
from rest_framework.test import APIClient

from school import factories, subdomains, tokens
from school.enums import UserRole
from school.models import AuditLog, School
from school.tests.test_schools_api import a_payload

SCHOOLS = "/api/v1/schools"
CHECK = "/api/v1/schools/subdomain-check"


class Stem(SimpleTestCase):
    """How a name becomes an address. No database: `_stem` reads nothing."""

    def test_words_become_hyphenated_lower_case(self):
        self.assertEqual("greenfield-academy", subdomains._stem("Greenfield Academy"))

    def test_an_apostrophe_joins_its_word_and_punctuation_splits(self):
        self.assertEqual("st-marys-convent-school", subdomains._stem("St. Mary's Convent School"))

    def test_accents_are_dropped_to_ascii(self):
        self.assertEqual("ecole-sainte-helene", subdomains._stem("École Sainte-Hélène"))

    def test_runs_of_separators_make_one_hyphen(self):
        self.assertEqual("a-b-academy", subdomains._stem("A  --  B // Academy"))

    def test_a_long_name_is_cut_to_thirty_without_a_trailing_hyphen(self):
        stem = subdomains._stem("The International Residential School Of Excellence")

        self.assertLessEqual(len(stem), 30)
        self.assertFalse(stem.endswith("-"))

    def test_a_name_too_short_or_without_latin_letters_still_gets_an_address(self):
        self.assertEqual("ab-school", subdomains._stem("AB"))
        self.assertEqual("school", subdomains._stem("विद्यालय"))


class Rules(TestCase):
    def test_a_good_address_has_no_problem(self):
        self.assertIsNone(subdomains.problem("greenfield-2"))

    def test_length(self):
        self.assertIn("3 to 30", subdomains.problem("ab"))
        self.assertIn("3 to 30", subdomains.problem("a" * 31))
        self.assertIsNone(subdomains.problem("a" * 30))

    def test_characters_and_hyphens_at_the_ends(self):
        for bad in ("green_field", "green.field", "green field", "-green", "green-", "grëen"):
            with self.subTest(bad=bad):
                self.assertIn("lower-case letters", subdomains.problem(bad))

    def test_two_hyphens_in_a_row_are_refused(self):
        # "xn--" is how DNS spells an internationalised name.
        self.assertIn("two hyphens", subdomains.problem("xn--green"))

    def test_the_platforms_own_names_are_reserved(self):
        for name in ("www", "api", "admin", "mail", "school365ai"):
            with self.subTest(name=name):
                self.assertIn("kept for School365AI", subdomains.problem(name))

    def test_taken_unless_it_is_the_school_being_edited(self):
        school = factories.SchoolFactory(subdomain="greenfield")

        self.assertIn("already used", subdomains.problem("greenfield"))
        self.assertIsNone(subdomains.problem("greenfield", school_id=school.id))

    def test_a_suggestion_skips_taken_and_reserved_names(self):
        factories.SchoolFactory(subdomain="greenfield")
        factories.SchoolFactory(subdomain="greenfield-2")

        self.assertEqual("greenfield-3", subdomains.suggest("Greenfield"))
        self.assertEqual("www-2", subdomains.suggest("WWW"))

    def test_a_suggestion_with_a_number_still_fits_in_thirty(self):
        long_name = "Abcdefghij Klmnopqrst Uvwxyzabcd"
        factories.SchoolFactory(subdomain=subdomains._stem(long_name))

        suggestion = subdomains.suggest(long_name)

        self.assertLessEqual(len(suggestion), 30)
        self.assertTrue(suggestion.endswith("-2"))
        self.assertIsNone(subdomains.problem(suggestion))

    @override_settings(TENANT_BASE_DOMAIN="example.test")
    def test_the_portal_address_uses_the_configured_domain(self):
        self.assertEqual("https://abc.example.test", subdomains.portal_url("abc"))
        self.assertIsNone(subdomains.portal_url(None))


class SubdomainApiTest(TestCase):
    def setUp(self):
        cache.clear()
        self.root = self.as_user(factories.UserFactory(school=None, role=UserRole.SUPER_ADMIN))

    def as_user(self, user) -> APIClient:
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION="Bearer " + tokens.issue(user))

        return client

    def create(self, **overrides):
        return self.root.post(SCHOOLS, a_payload(**overrides), format="json")

    def edit(self, school, **fields):
        return self.root.patch(f"{SCHOOLS}/{school.id}", fields, format="json")


class Creating(SubdomainApiTest):
    def test_a_typed_address_is_kept_lower_case(self):
        response = self.create(subdomain="  GreenField  ")

        self.assertEqual(201, response.status_code, response.data)
        self.assertEqual("greenfield", response.data["subdomain"])
        self.assertEqual("https://greenfield.school365ai.com", response.data["portal_url"])

    def test_left_blank_one_is_made_from_the_name(self):
        for blank in (None, "", "   "):
            with self.subTest(blank=blank):
                School.objects.filter(email="head@greenfield.invalid").delete()

                response = self.create(subdomain=blank)

                self.assertEqual(201, response.status_code, response.data)
                self.assertEqual("greenfield-academy", response.data["subdomain"])

    def test_left_out_one_is_made_from_the_name(self):
        response = self.create()

        self.assertEqual(201, response.status_code, response.data)
        self.assertEqual("greenfield-academy", response.data["subdomain"])

    def test_a_second_school_with_the_same_name_gets_the_next_free_one(self):
        factories.SchoolFactory(subdomain="greenfield-academy")

        response = self.create()

        self.assertEqual("greenfield-academy-2", response.data["subdomain"])

    def test_an_address_another_school_has_is_refused_whatever_the_case(self):
        factories.SchoolFactory(subdomain="greenfield")

        response = self.create(subdomain="GREENFIELD")

        self.assertEqual(422, response.status_code)
        self.assertIn("already used", response.data["details"]["errors"]["subdomain"][0])
        self.assertFalse(School.objects.filter(email="head@greenfield.invalid").exists())

    def test_a_bad_or_reserved_address_is_refused_with_a_reason(self):
        for bad, reason in (("ab", "3 to 30"), ("green_field", "lower-case"), ("www", "kept for"), ("a--b", "two hyphens")):
            with self.subTest(bad=bad):
                response = self.create(subdomain=bad)

                self.assertEqual(422, response.status_code)
                self.assertIn(reason, response.data["details"]["errors"]["subdomain"][0])

    def test_a_branch_gets_no_address(self):
        group = factories.SchoolFactory(subdomain="greenfield-group")

        response = self.create(parent_school_id=group.id)

        self.assertEqual(201, response.status_code, response.data)
        self.assertIsNone(response.data["subdomain"])
        self.assertIsNone(response.data["portal_url"])

    def test_a_branch_may_not_be_given_one(self):
        group = factories.SchoolFactory(subdomain="greenfield-group")

        response = self.create(parent_school_id=group.id, subdomain="greenfield-north")

        self.assertEqual(422, response.status_code)
        self.assertIn("through its group's address", response.data["details"]["errors"]["subdomain"][0])


class Editing(SubdomainApiTest):
    def setUp(self):
        super().setUp()
        self.school = factories.SchoolFactory(name="Standalone High", subdomain="standalone-high")

    def test_a_super_admin_changes_the_address_and_it_is_audited(self):
        response = self.edit(self.school, subdomain="Standalone")

        self.assertEqual(200, response.status_code, response.data)
        self.assertEqual("standalone", response.data["subdomain"])

        entry = AuditLog.objects.filter(module="schools", entity_id=self.school.id).latest("id")
        self.assertEqual("standalone-high", entry.old_values["subdomain"])
        self.assertEqual("standalone", entry.new_values["subdomain"])

    def test_keeping_its_own_address_is_not_taken(self):
        response = self.edit(self.school, subdomain="standalone-high", name="Standalone High School")

        self.assertEqual(200, response.status_code, response.data)
        self.assertEqual("standalone-high", response.data["subdomain"])

    def test_an_edit_that_leaves_the_address_out_keeps_it(self):
        response = self.edit(self.school, name="Renamed High")

        self.assertEqual("standalone-high", response.data["subdomain"])

    def test_the_address_cannot_be_emptied(self):
        response = self.edit(self.school, subdomain="")

        self.assertEqual(422, response.status_code)
        self.assertIn("cannot be left empty", response.data["details"]["errors"]["subdomain"][0])

    def test_another_schools_address_is_refused(self):
        factories.SchoolFactory(subdomain="taken-one")

        response = self.edit(self.school, subdomain="taken-one")

        self.assertEqual(422, response.status_code)
        self.school.refresh_from_db()
        self.assertEqual("standalone-high", self.school.subdomain)

    def test_becoming_a_branch_clears_the_address_in_the_same_save(self):
        group = factories.SchoolFactory(subdomain="the-group")

        # The edit form sends every field, the current address included.
        response = self.edit(self.school, parent_school_id=group.id, subdomain="standalone-high")

        self.assertEqual(200, response.status_code, response.data)
        self.assertIsNone(response.data["subdomain"])
        self.assertEqual(1, School.objects.filter(subdomain__isnull=True, pk=self.school.id).count())

    def test_becoming_a_branch_with_a_new_address_is_refused(self):
        group = factories.SchoolFactory(subdomain="the-group")

        response = self.edit(self.school, parent_school_id=group.id, subdomain="something-new")

        self.assertEqual(422, response.status_code)

    def test_a_branch_leaving_its_group_gets_an_address_back(self):
        group = factories.SchoolFactory(subdomain="the-group")
        branch = factories.SchoolFactory(name="North Branch", parent_school=group)

        response = self.edit(branch, parent_school_id=None, subdomain="")

        self.assertEqual(200, response.status_code, response.data)
        self.assertEqual("north-branch", response.data["subdomain"])

    def test_a_branch_leaving_may_choose_its_own(self):
        group = factories.SchoolFactory(subdomain="the-group")
        branch = factories.SchoolFactory(name="North Branch", parent_school=group)

        response = self.edit(branch, parent_school_id=None, subdomain="north")

        self.assertEqual("north", response.data["subdomain"])

    def test_nobody_but_a_super_admin_changes_an_address(self):
        group = factories.SchoolFactory(subdomain="the-group")
        branch = factories.SchoolFactory(parent_school=group)

        for role, school in ((UserRole.SCHOOL_ADMIN, self.school), (UserRole.GROUP_ADMIN, group), (UserRole.TEACHER, self.school)):
            with self.subTest(role=role):
                client = self.as_user(factories.UserFactory(school=school, role=role))

                response = client.patch(f"{SCHOOLS}/{school.id}", {"subdomain": "mine-now"}, format="json")

                self.assertEqual(403, response.status_code)

        self.school.refresh_from_db()
        group.refresh_from_db()
        branch.refresh_from_db()
        self.assertEqual("standalone-high", self.school.subdomain)
        self.assertEqual("the-group", group.subdomain)


class Checking(SubdomainApiTest):
    def check(self, client=None, **params):
        return (client or self.root).get(CHECK, params)

    def test_a_free_address(self):
        response = self.check(subdomain="Brand-New")

        self.assertEqual(200, response.status_code)
        self.assertEqual(
            {"subdomain": "brand-new", "available": True, "message": None, "portal_url": "https://brand-new.school365ai.com"},
            response.data,
        )

    def test_a_taken_address_says_why(self):
        factories.SchoolFactory(subdomain="taken")

        response = self.check(subdomain="taken")

        self.assertFalse(response.data["available"])
        self.assertIn("already used", response.data["message"])
        self.assertIsNone(response.data["portal_url"])

    def test_the_school_being_edited_may_keep_its_own(self):
        school = factories.SchoolFactory(subdomain="mine")

        self.assertTrue(self.check(subdomain="mine", school_id=school.id).data["available"])

    def test_a_name_alone_gets_a_free_suggestion(self):
        factories.SchoolFactory(subdomain="greenfield-academy")

        response = self.check(name="Greenfield Academy")

        self.assertEqual("greenfield-academy-2", response.data["subdomain"])
        self.assertTrue(response.data["available"])

    def test_nothing_to_check_is_a_422(self):
        response = self.check()

        self.assertEqual(422, response.status_code)
        self.assertIn("subdomain", response.data["details"]["errors"])

    def test_a_school_id_that_is_not_a_number_is_a_422(self):
        response = self.check(subdomain="abc", school_id="1 or 1=1")

        self.assertEqual(422, response.status_code)

    def test_only_a_super_admin_may_ask(self):
        school = factories.SchoolFactory()

        for role in (UserRole.SCHOOL_ADMIN, UserRole.GROUP_ADMIN, UserRole.TEACHER, UserRole.ACCOUNTANT):
            with self.subTest(role=role):
                client = self.as_user(factories.UserFactory(school=school, role=role))

                self.assertEqual(403, self.check(client, subdomain="abc").status_code)

    def test_signed_out_is_a_401(self):
        self.assertEqual(401, APIClient().get(CHECK, {"subdomain": "abc"}).status_code)


class FillingInExistingSchools(TestCase):
    """The migration's fill, run again over rows made without an address."""

    def fill_in(self):
        migration = importlib.import_module("school.migrations.0004_school_subdomain")
        migration.fill_in(apps, None)

    def test_every_tenant_gets_one_and_branches_none(self):
        first = factories.SchoolFactory(name="Greenfield Academy")
        second = factories.SchoolFactory(name="Greenfield  Academy!")
        reserved = factories.SchoolFactory(name="WWW")
        group = factories.SchoolFactory(name="Mary's Group")
        branch = factories.SchoolFactory(name="Mary's North", parent_school=group)
        kept = factories.SchoolFactory(name="Already Named", subdomain="kept")

        self.fill_in()

        for school in (first, second, reserved, group, branch, kept):
            school.refresh_from_db()

        # Oldest first keeps the plain name.
        self.assertEqual("greenfield-academy", first.subdomain)
        self.assertEqual("greenfield-academy-2", second.subdomain)
        self.assertEqual("www-2", reserved.subdomain)
        self.assertEqual("marys-group", group.subdomain)
        self.assertIsNone(branch.subdomain)
        self.assertEqual("kept", kept.subdomain)

    def test_running_it_twice_changes_nothing(self):
        school = factories.SchoolFactory(name="Greenfield Academy")

        self.fill_in()
        self.fill_in()

        school.refresh_from_db()
        self.assertEqual("greenfield-academy", school.subdomain)
