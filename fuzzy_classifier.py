from thefuzz import fuzz, process

DEPARTMENT_KEYWORDS: dict[str, list[str]] = {
    "HR": [
        "leave",
        "annual leave",
        "payroll",
        "salary",
        "onboarding",
        "policy",
        "benefits",
        "attendance",
        "hr",
    ],
    "IT": [
        "vpn",
        "password",
        "reset password",
        "laptop",
        "email",
        "login",
        "server",
        "network",
        "software",
        "access",
        "it",
    ],
}

PRIORITY_KEYWORDS: dict[str, list[str]] = {
    "High": [
        "urgent",
        "asap",
        "critical",
        "emergency",
        "down",
        "blocked",
        "immediately",
    ],
    "Medium": [
        "soon",
        "moderate",
        "request",
        "inquiry",
        "update",
        "help",
    ],
    "Low": [
        "low priority",
        "whenever",
        "minor",
        "question",
        "general info",
        "fyi",
    ],
}


def _best_category_match(text: str, category_map: dict[str, list[str]], default: str, threshold: int = 70) -> str:
    cleaned = (text or "").strip().lower()
    if not cleaned:
        return default

    best_category = default
    best_score = 0

    for category, keywords in category_map.items():
        # Check exact substring hits first, then fuzzy token/partial ratios
        for kw in keywords:
            if kw in cleaned:
                score = 100
            else:
                # Extract best matching window/token score against the text
                match = process.extractOne(kw, [cleaned], scorer=fuzz.partial_ratio)
                score = match[1] if match else 0

            if score > best_score:
                best_score = score
                best_category = category

    return best_category if best_score >= threshold else default


def classify_email_fuzzy(subject: str | None, body: str | None) -> tuple[str, str]:
    combined_text = f"{subject or ''} {body or ''}".strip()
    department = _best_category_match(combined_text, DEPARTMENT_KEYWORDS, default="General", threshold=75)
    priority = _best_category_match(combined_text, PRIORITY_KEYWORDS, default="Medium", threshold=75)
    return department, priority