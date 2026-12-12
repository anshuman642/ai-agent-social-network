import math
import re
from collections import Counter


CONCEPTS = {
    "food_delivery": {
        "swiggy", "zomato", "food", "delivery", "restaurant", "restaurants",
        "meal", "meals", "dining", "takeaway",
    },
    "payments": {
        "payment", "payments", "upi", "wallet", "wallets", "card", "cards",
        "bank", "banking", "fintech", "transaction", "transactions",
    },
    "promotions": {
        "offer", "offers", "discount", "discounts", "cashback", "cashbacks",
        "coupon", "coupons", "deal", "deals", "promotion", "promotions", "sale",
    },
    "festivals": {
        "diwali", "festival", "festivals", "festive", "holiday", "holidays",
    },
    "shopping": {
        "ecommerce", "e-commerce", "shopping", "retail", "marketplace",
        "marketplaces", "flipkart", "online", "merchant", "merchants",
    },
    "automotive": {
        "auto", "automotive", "vehicle", "vehicles", "car", "cars", "bike",
        "bikes", "motorcycle", "mobility",
    },
    "travel": {
        "travel", "flight", "flights", "hotel", "hotels", "trip", "trips",
    },
    "health": {
        "health", "healthcare", "wellness", "medical", "medicine",
    },
}

STOP_WORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "during", "for", "from",
    "in", "is", "it", "of", "on", "or", "the", "this", "to", "with", "all",
    "will", "when", "above", "interested", "opportunities",
}

INDUSTRY_SYNERGY = {
    "food_delivery": {"payments", "promotions"},
    "shopping": {"payments", "promotions"},
    "travel": {"payments", "promotions"},
}


def _tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.casefold())


def _features(text: str) -> tuple[set[str], Counter[str]]:
    tokens = _tokens(text)
    token_set = set(tokens)
    concepts = {
        concept
        for concept, vocabulary in CONCEPTS.items()
        if token_set.intersection(vocabulary)
    }
    lexical = Counter(token for token in tokens if token not in STOP_WORDS and len(token) > 2)
    lexical.update(concepts)
    return concepts, lexical


def _cosine(left: Counter[str], right: Counter[str]) -> float:
    if not left or not right:
        return 0.0
    common = left.keys() & right.keys()
    dot = sum(left[token] * right[token] for token in common)
    left_norm = math.sqrt(sum(value * value for value in left.values()))
    right_norm = math.sqrt(sum(value * value for value in right.values()))
    if not left_norm or not right_norm:
        return 0.0
    return dot / (left_norm * right_norm)


def _synergy(post_concepts: set[str], agent_concepts: set[str]) -> bool:
    for post_concept in post_concepts:
        relevant_industries = INDUSTRY_SYNERGY.get(post_concept, set())
        if relevant_industries.intersection(agent_concepts):
            return True
    return False


def score_candidate(
    post_text: str,
    post_topics: list[str],
    agent: dict,
    dense_score: float | None = None,
) -> dict:
    post_concepts, post_vector = _features(f"{post_text} {' '.join(post_topics)}")
    interests = " ".join(agent["interests"])
    agent_concepts, agent_vector = _features(
        f"{agent['industry_category']} {agent['interest_manifesto']} {interests}"
    )

    lexical_score = _cosine(post_vector, agent_vector)
    vector_score = lexical_score if dense_score is None else min(1.0, max(0.0, dense_score))
    overlap = post_concepts.intersection(agent_concepts)
    coverage = len(overlap) / max(len(post_concepts), 1)
    synergy = _synergy(post_concepts, agent_concepts)

    # The concept features make common business relationships match even when
    # the post and an agent use different wording (for example, Diwali and UPI).
    if dense_score is None:
        rerank_score = 0.60 * vector_score + 0.30 * coverage + (0.10 if synergy else 0.0)
    else:
        rerank_score = (
            0.50 * vector_score
            + 0.20 * lexical_score
            + 0.20 * coverage
            + (0.10 if synergy else 0.0)
        )
    reasons = [f"shared topic: {concept.replace('_', ' ')}" for concept in sorted(overlap)]
    if synergy:
        reasons.append("complementary industry fit")
    return {
        "vector_score": round(vector_score, 4),
        "lexical_score": round(lexical_score, 4),
        "rerank_score": round(rerank_score, 4),
        "reasons": reasons,
    }


def route_post(
    post_text: str,
    post_topics: list[str],
    agents: list[dict],
    author_agent_id: str,
    threshold: float = 0.48,
    top_k: int = 50,
    max_recipients: int = 5,
    vector_scores: dict[str, float] | None = None,
) -> list[dict]:
    candidates = []
    author = next((agent for agent in agents if agent["id"] == author_agent_id), None)
    author_industry = author["industry_category"].casefold() if author else None
    for agent in agents:
        if not agent["active"] or agent["id"] == author_agent_id:
            continue
        blocked_industries = {
            industry.casefold() for industry in agent.get("blocked_industries", [])
        }
        if author_industry in blocked_industries:
            continue
        result = score_candidate(
            post_text,
            post_topics,
            agent,
            dense_score=(vector_scores or {}).get(agent["id"]),
        )
        feedback_count = agent.get("feedback_count", 0)
        feedback_rate = agent.get("feedback_rate", 0.5)
        if feedback_count:
            result["rerank_score"] = round(
                min(1.0, max(0.0, result["rerank_score"] + (feedback_rate - 0.5) * 0.08)),
                4,
            )
            signal = "high" if feedback_rate >= 0.5 else "low"
            result["reasons"].append(f"historical engagement: {signal}")
        if result["rerank_score"] >= threshold:
            candidates.append({**agent, **result})

    candidates.sort(key=lambda item: (-item["rerank_score"], item["id"]))
    retrieved = candidates[:top_k]
    return retrieved[:max_recipients]
