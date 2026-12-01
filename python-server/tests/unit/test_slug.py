"""Port of node-reference:server/test/slug.test.ts (8 cases). White-box: qbase_server.projects.slug (module not built yet).

slug_for returns a dict with the same shape as Node's result: {"ok": True, "slug": ...} or {"ok": False, "error": ...}.
"""

from __future__ import annotations

from helpers import impl


def slug():
    return impl("qbase_server.projects.slug")


class TestSlugify:
    def test_keeps_the_case_and_joins_words_with_dashes(self):
        assert slug().slugify("Qubdi") == "Qubdi"
        assert slug().slugify("My Team") == "My-Team"
        assert slug().slugify("  spaced   out  ") == "spaced-out"

    def test_drops_characters_that_do_not_belong_in_a_url(self):
        assert slug().slugify("Billing & Payments (EU)") == "Billing-Payments-EU"
        assert slug().slugify("a/b\\c?d#e") == "abcde"
        assert slug().slugify("--edge--") == "edge"
        assert slug().slugify("v1.2_beta") == "v1.2_beta"

    def test_keeps_letters_and_digits_from_any_language(self):
        assert slug().slugify("მერმე") == "მერმე"
        assert slug().slugify("Проект 2") == "Проект-2"

    def test_returns_an_empty_string_when_nothing_usable_is_left(self):
        assert slug().slugify("   ") == ""
        assert slug().slugify("!!!") == ""
        assert slug().slugify("---") == ""


class TestSlugFor:
    def test_accepts_ordinary_names(self):
        assert slug().slug_for("Merme") == {"ok": True, "slug": "Merme"}

    def test_rejects_names_that_produce_no_slug(self):
        assert slug().slug_for("???") == {"ok": False, "error": "invalid_name"}

    def test_rejects_names_that_would_shadow_an_app_path_in_any_case(self):
        for reserved in slug().RESERVED_SLUGS:
            assert slug().slug_for(reserved) == {"ok": False, "error": "reserved_name"}
            assert slug().slug_for(reserved.upper()) == {"ok": False, "error": "reserved_name"}
        assert slug().slug_for("Admin!") == {"ok": False, "error": "reserved_name"}

    def test_allows_names_that_only_contain_a_reserved_word(self):
        assert slug().slug_for("Admin Tools") == {"ok": True, "slug": "Admin-Tools"}
