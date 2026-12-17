"""Choose which pages to send, within a token budget."""

KEYWORDS = {
    "revenue": 3, "sales": 2, "organic": 3, "constant exchange": 3, "operating income": 4,
    "operating margin": 4, "recurring operating": 4, "net income": 3, "free cash flow": 3,
    "gross margin": 3, "outlook": 4, "strategy": 3, "beauty": 3, "fragrance": 3, "leather": 2,
    "stores": 2, "asia": 2, "china": 2, "americas": 2, "japan": 2, "price": 2,
    "capital expenditure": 3, "acquisition": 3, "risk": 1, "creative director": 3,
    "chief executive": 2,
}


def estimate_tokens(text):
    """Rough token count."""
    return len(text) // 4 + 10


def select_pages(documents, budget):
    """Return {doc_id: {"read": [...], "skipped": [...], "empty": [...]}} with 1-based pages."""
    result, cands = {}, []
    for d in documents:
        result[d["id"]] = {"read": [], "skipped": [], "empty": []}
        for n, text in enumerate(d["pages"], 1):
            if len("".join(text.split())) < 40:
                result[d["id"]]["empty"].append(n)
            else:
                cands.append((d["id"], n, text))
    if sum(estimate_tokens(t) for _, _, t in cands) <= budget:
        chosen = cands
    else:
        def score(c):
            low = c[2].casefold()
            s = sum(w * min(low.count(k), 3) for k, w in KEYWORDS.items())
            return s + (15 if c[1] <= 2 else 0)
        order = sorted(range(len(cands)), key=lambda i: (-score(cands[i]), i))
        used, keep = 0, set()
        for i in order:
            cost = estimate_tokens(cands[i][2])
            if used + cost <= budget:
                used += cost
                keep.add(i)
        chosen = [c for i, c in enumerate(cands) if i in keep]
    keep_keys = {(c[0], c[1]) for c in chosen}
    for doc_id, n, _ in cands:
        result[doc_id]["read" if (doc_id, n) in keep_keys else "skipped"].append(n)
    return result
