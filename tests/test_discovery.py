import unittest
from datetime import timedelta

from discover import linkedin_query
from jobbot.models import SearchQuery, REMOTE
from jobbot.sources.linkedin import build_param_sets, MAX_REQUESTS_PER_FETCH


class SearchCoverageTests(unittest.TestCase):
    def test_search_budget_rotates_across_all_roles(self):
        roles = ("backend engineer", "senior software engineer", "platform engineer",
                 "software engineer", "AI platform engineer")
        for query in (SearchQuery(roles, locations=("Bengaluru", "Bangalore")),
                      SearchQuery(roles, locations=("India",), workplaces=(REMOTE,))):
            keywords = set()
            for cycle in range(5):
                searches = build_param_sets(linkedin_query(query, cycle), timedelta(hours=1))
                self.assertLessEqual(len(searches), MAX_REQUESTS_PER_FETCH)
                keywords.update(p["keywords"].removesuffix(" remote") for p in searches)
            self.assertEqual(keywords, set(roles))
