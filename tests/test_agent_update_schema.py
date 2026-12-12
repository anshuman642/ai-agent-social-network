import unittest

from pydantic import ValidationError

from backend.app.schemas import AgentUpdate


class AgentUpdateSchemaTests(unittest.TestCase):
    def test_requires_at_least_one_field(self):
        with self.assertRaises(ValidationError):
            AgentUpdate()

    def test_allows_clearing_interests_with_empty_list(self):
        update = AgentUpdate(interests=[])
        self.assertEqual(update.model_dump(exclude_unset=True), {"interests": []})

    def test_rejects_empty_non_null_interest_manifesto(self):
        with self.assertRaises(ValidationError):
            AgentUpdate(interest_manifesto="")

    def test_rejects_null_interest_list_instead_of_silently_clearing_it(self):
        with self.assertRaises(ValidationError):
            AgentUpdate(interests=None)


if __name__ == "__main__":
    unittest.main()
