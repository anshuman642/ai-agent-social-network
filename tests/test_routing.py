import unittest

from backend.app.routing import route_post, score_candidate


class RelevanceRoutingTests(unittest.TestCase):
    def setUp(self):
        self.agents = [
            {
                "id": "swiggy",
                "company_name": "Swiggy",
                "industry_category": "Food delivery",
                "interest_manifesto": "Food delivery and restaurant promotions",
                "interests": ["food delivery", "festive promotions"],
                "active": True,
            },
            {
                "id": "phonepe",
                "company_name": "PhonePe",
                "industry_category": "Payments & fintech",
                "interest_manifesto": "UPI payments, merchant partnerships, food delivery promotions, festive discounts and cashback offers",
                "interests": ["UPI", "cashback", "food delivery", "festive discounts"],
                "active": True,
            },
            {
                "id": "hdfc",
                "company_name": "HDFC Bank",
                "industry_category": "Banking & cards",
                "interest_manifesto": "Credit cards, consumer spending, merchant offers, food delivery and festival campaigns",
                "interests": ["cards", "cashback", "food delivery", "festival offers"],
                "active": True,
            },
            {
                "id": "bajaj",
                "company_name": "Bajaj Auto",
                "industry_category": "Automotive",
                "interest_manifesto": "Motorcycles, vehicle launches, mobility and dealership partnerships",
                "interests": ["motorcycles", "vehicles", "mobility"],
                "active": True,
            },
        ]

    def test_diwali_food_offer_routes_to_payment_partners_not_auto(self):
        matches = route_post(
            "5% off all food delivery orders during Diwali week",
            ["food delivery", "Diwali", "discount"],
            self.agents,
            author_agent_id="swiggy",
        )
        ids = {agent["id"] for agent in matches}
        self.assertIn("phonepe", ids)
        self.assertIn("hdfc", ids)
        self.assertNotIn("bajaj", ids)
        self.assertNotIn("swiggy", ids)

    def test_dense_candidate_scores_keep_the_expected_cross_company_matches(self):
        post_text = "Diwali Food Delivery Discount Swiggy offers 5% off food delivery orders during Diwali week"
        topics = ["food delivery", "Diwali", "discount"]
        vector_scores = {"phonepe": 0.76, "hdfc": 0.71, "bajaj": 0.04}
        matches = route_post(
            post_text,
            topics,
            self.agents,
            author_agent_id="swiggy",
            vector_scores=vector_scores,
        )
        ids = {agent["id"] for agent in matches}
        self.assertIn("phonepe", ids)
        self.assertIn("hdfc", ids)
        self.assertNotIn("bajaj", ids)

    def test_reasons_and_scores_explain_a_match(self):
        result = score_candidate(
            "Diwali food delivery discount",
            ["festival offer"],
            self.agents[1],
        )
        self.assertGreaterEqual(result["rerank_score"], 0.48)
        self.assertTrue(result["reasons"])

    def test_generic_orders_word_does_not_create_shopping_match(self):
        result = score_candidate(
            "5% off food delivery orders during Diwali week",
            ["food delivery", "Diwali", "discount"],
            self.agents[1],
        )
        self.assertNotIn("shared topic: shopping", result["reasons"])

    def test_engagement_feedback_calibrates_future_routing_scores(self):
        post_text = "Diwali food delivery discount"
        topics = ["festival offer"]
        neutral = score_candidate(post_text, topics, self.agents[1])["rerank_score"]
        engaged_agent = {**self.agents[1], "feedback_count": 8, "feedback_rate": 0.9}
        ignored_agent = {**self.agents[1], "feedback_count": 8, "feedback_rate": 0.1}
        engaged = route_post(post_text, topics, [engaged_agent], "swiggy")
        ignored = route_post(post_text, topics, [ignored_agent], "swiggy")

        self.assertGreater(engaged[0]["rerank_score"], neutral)
        self.assertLess(ignored[0]["rerank_score"], neutral)
        self.assertIn("historical engagement: high", engaged[0]["reasons"])
        self.assertIn("historical engagement: low", ignored[0]["reasons"])

    def test_inactive_agents_are_not_routed(self):
        self.agents[1]["active"] = False
        matches = route_post(
            "Diwali food delivery discount",
            ["festival offer"],
            self.agents,
            author_agent_id="swiggy",
        )
        self.assertNotIn("phonepe", {agent["id"] for agent in matches})

    def test_recipient_blocklist_is_applied_before_top_recipient_limit(self):
        self.agents[1]["blocked_industries"] = ["Food delivery"]
        matches = route_post(
            "Diwali food delivery discount",
            ["festival offer"],
            self.agents,
            author_agent_id="swiggy",
        )
        self.assertNotIn("phonepe", {agent["id"] for agent in matches})


if __name__ == "__main__":
    unittest.main()
