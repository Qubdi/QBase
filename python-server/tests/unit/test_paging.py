"""Port of node-reference:server/test/paging.test.ts (11 cases). White-box: qbase_server.lib.paging (module not built yet).

Contract chosen for the Python module: `PagingQuery` is a Pydantic model (page, limit, q) validated from the raw
query-string values with `PagingQuery.model_validate(dict)`; a failure is pydantic.ValidationError, whose
`errors()[0]["loc"]` names the field (the offset cap is reported on `page`, as Node reports it). offset_of, page_of and contains_pattern are plain functions.
"""

from __future__ import annotations

import pydantic

from helpers import impl


def paging():
    return impl("qbase_server.lib.paging")


def parse(raw: dict):
    return paging().PagingQuery.model_validate(raw)


def succeeds(raw: dict) -> bool:
    try:
        parse(raw)
    except pydantic.ValidationError:
        return False
    return True


class TestPagingQuery:
    def test_defaults_to_the_first_page(self):
        p = parse({})
        assert (p.page, p.limit, p.q) == (1, paging().DEFAULT_PAGE_SIZE, None)

    def test_reads_numbers_from_the_query_string_and_trims_the_search_text(self):
        p = parse({"page": "3", "limit": "10", "q": "  ann "})
        assert (p.page, p.limit, p.q) == (3, 10, "ann")

    def test_treats_a_blank_search_as_no_search(self):
        assert parse({"q": "   "}).q is None

    def test_rejects_out_of_range_values(self):
        assert succeeds({"page": "0"}) is False
        assert succeeds({"limit": "0"}) is False
        assert succeeds({"limit": str(paging().MAX_PAGE_SIZE + 1)}) is False
        assert succeeds({"page": "1.5"}) is False
        assert succeeds({"q": "x" * 101}) is False


class TestPagingQueryOffsetCap:
    def test_allows_the_last_page_that_starts_within_the_cap_and_refuses_the_next(self):
        limit = 20
        last = paging().MAX_OFFSET // limit + 1  # offset == MAX_OFFSET
        assert succeeds({"page": str(last), "limit": str(limit)}) is True
        assert succeeds({"page": str(last + 1), "limit": str(limit)}) is False

    def test_depends_on_the_page_size_not_on_the_page_number_alone(self):
        assert succeeds({"page": "101", "limit": "100"}) is True
        assert succeeds({"page": "102", "limit": "100"}) is False
        assert succeeds({"page": "102", "limit": "10"}) is True

    def test_refuses_a_huge_page_without_reaching_the_database(self):
        try:
            parse({"page": "999999999999"})
        except pydantic.ValidationError as e:
            assert e.errors()[0]["loc"] == ("page",)
        else:
            raise AssertionError("a huge page was accepted")


class TestOffsetOfPageOf:
    def test_skips_the_earlier_pages(self):
        assert paging().offset_of({"page": 1, "limit": 10}) == 0
        assert paging().offset_of({"page": 3, "limit": 10}) == 20

    def test_wraps_the_rows_with_the_total_and_the_paging_used(self):
        assert paging().page_of(["a"], 41, {"page": 2, "limit": 10}) == {
            "items": ["a"],
            "total": 41,
            "page": 2,
            "limit": 10,
        }


class TestContainsPattern:
    def test_matches_anywhere_in_the_text(self):
        assert paging().contains_pattern("ann") == "%ann%"

    def test_escapes_like_wildcards_so_they_are_searched_literally(self):
        assert paging().contains_pattern("50%") == "%50\\%%"
        assert paging().contains_pattern("a_b") == "%a\\_b%"
        assert paging().contains_pattern("back\\slash") == "%back\\\\slash%"
