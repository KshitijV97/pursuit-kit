import unittest
from career import change, review, ReviewError

NOTES = "# Work experience\n## Engineer at Example\n- Reduced latency by 35%.\n- Maintained Redis."


class CareerTests(unittest.TestCase):
    def setUp(self):
        self.state = {}
        self.group = review(NOTES, {})[0]["groups"][0]["id"]

    def update(self, **payload):
        revision = review(NOTES, self.state)[0]["revision"]
        self.state = change(NOTES, self.state, dict(payload, revision=revision))
        return review(NOTES, self.state)

    def test_imported_course_keeps_its_own_section(self):
        view, _ = self.update(action="import", kind="Note", label="Training", category="Courses",
                              heading="Online learning", content="Deployment Essentials")
        _, combined = self.update(action="resolve", id=view["pending"][0]["id"], value="Deployment Essentials")
        self.assertIn("# Courses\n## Online learning\n- Deployment Essentials", combined)

    def test_reconcile_and_reopen_only_changed_claims(self):
        source = dict(action="import", kind="Resume", label="CV", group=self.group)
        view, combined = self.update(**source, content="Reduced latency by 40%.")
        stale = view["revision"]
        self.assertNotIn("35%", combined)
        self.assertIn("Redis", combined)
        view, _ = self.update(action="import", kind="LinkedIn", label="Export", group=self.group,
                              content="Reduced latency by 35%.\nMigrated MySQL.")
        self.assertEqual(3, len(view["pending"][0]["options"]))
        for item in view["pending"]:
            view, combined = self.update(action="resolve", id=item["id"], value=item["options"][0]["value"])
        self.assertIn("35%", combined)
        self.assertIn("Migrated MySQL.", combined)
        view, _ = self.update(**source, content="  Reduced latency by 40%")
        self.assertFalse(view["pending"])
        view, combined = self.update(**source, content="Reduced latency by 50%.")
        self.assertEqual(len(view["pending"]), 1)
        self.assertIn("35%", view["pending"][0]["previous"])
        self.assertNotIn("35%", combined)
        with self.assertRaises(ReviewError):
            change(NOTES, self.state, {"revision": stale, "action": "remove"})

    def test_title_blocks_role_until_confirmed(self):
        view, combined = self.update(action="import", kind="LinkedIn", label="Export", group=self.group,
                                     content="## Developer at Example")
        self.assertNotIn("Redis", combined)
        view, combined = self.update(action="resolve", id=view["pending"][0]["id"], value="Developer at Example")
        self.assertIn("## Developer at Example", combined)
        self.assertIn("Redis", combined)

    def test_compare_paraphrase_and_skip(self):
        view, combined = self.update(action="import", kind="Resume", label="CV", group=self.group,
                                     content="Owned Redis infrastructure.", compare="Maintained Redis.")
        self.assertNotIn("Redis", combined)
        view, combined = self.update(action="resolve", id=view["pending"][0]["id"], skip=True)
        self.assertNotIn("Redis", combined)
        self.assertFalse(view["pending"])
