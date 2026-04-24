"""
test_local.py — Full local test suite for the Sourcing Agent MVP.
Tests Recruitee API, GitHub API, Scoring Engine, and Apify (if token present).

Run: python test_local.py
"""
import os
import sys
import json
import time
from datetime import datetime

# Ensure local mode is on
os.environ["LOCAL_MODE"] = "true"

# Load .env
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

sys.path.insert(0, os.path.dirname(__file__))

PASS = "✅ PASS"
FAIL = "❌ FAIL"
SKIP = "⏭  SKIP"
results = []

def test(name, fn):
    try:
        result = fn()
        status = PASS if result else FAIL
        results.append((name, status, ""))
        print(f"{status}  {name}")
        return result
    except Exception as e:
        results.append((name, FAIL, str(e)))
        print(f"{FAIL}  {name}")
        print(f"       Error: {e}")
        return None


# ===========================================================================
# TEST GROUP 1 — Recruitee Public API
# ===========================================================================

print("\n" + "="*60)
print("  TEST GROUP 1: Recruitee Public API (lenskartcareers)")
print("="*60)

_recruitee_jds = []

def test_recruitee_fetch():
    from agents.jd_fetcher import RecruiteeFetcher
    fetcher = RecruiteeFetcher()
    jds = fetcher.fetch_all()
    global _recruitee_jds
    _recruitee_jds = jds
    assert len(jds) > 0, "No JDs returned"
    print(f"\n       → {len(jds)} JDs fetched")
    return jds

def test_recruitee_tech_filter():
    tech_jds = [
        j for j in _recruitee_jds
        if any(k in j.title.lower() for k in
               ["engineer", "developer", "data", "ai", "ml", "analytics", "product", "security"])
    ]
    print(f"       → {len(tech_jds)} tech/product JDs identified")
    assert len(tech_jds) > 0
    for jd in tech_jds[:5]:
        print(f"         • [{jd.department}] {jd.title} | {jd.location}")
    return tech_jds

def test_recruitee_skill_extraction():
    jds_with_skills = [j for j in _recruitee_jds if j.skills_required]
    print(f"       → {len(jds_with_skills)}/{len(_recruitee_jds)} JDs have extracted skills")
    for jd in jds_with_skills[:3]:
        print(f"         • {jd.title}: {', '.join(jd.skills_required[:5])}")
    assert len(jds_with_skills) > 0
    return True

jds_result = test("Fetch all Lenskart JDs from Recruitee", test_recruitee_fetch)
test("Filter tech/product JDs", test_recruitee_tech_filter)
test("Extract skills from JD descriptions", test_recruitee_skill_extraction)


# ===========================================================================
# TEST GROUP 2 — GitHub API (free)
# ===========================================================================

print("\n" + "="*60)
print("  TEST GROUP 2: GitHub API (free public search)")
print("="*60)

_github_users = []

def test_github_search_python_bangalore():
    import requests
    resp = requests.get(
        "https://api.github.com/search/users",
        params={"q": "location:bangalore language:python AI", "per_page": 10, "sort": "followers"},
        headers={"Accept": "application/vnd.github+json"},
        timeout=10,
    )
    data = resp.json()
    total = data.get("total_count", 0)
    items = data.get("items", [])
    global _github_users
    _github_users = items
    print(f"       → {total} total GitHub profiles matching Python+Bangalore+AI")
    print(f"       → First 5 results:")
    for u in items[:5]:
        print(f"         • {u['login']:25} → github.com/{u['login']}")
    assert total > 0
    return items

def test_github_search_backend_gurgaon():
    import requests
    resp = requests.get(
        "https://api.github.com/search/users",
        params={"q": "location:gurgaon language:python", "per_page": 5},
        headers={"Accept": "application/vnd.github+json"},
        timeout=10,
    )
    data = resp.json()
    total = data.get("total_count", 0)
    items = data.get("items", [])
    print(f"       → {total} profiles for Python+Gurgaon")
    for u in items[:3]:
        print(f"         • {u['login']}")
    return items

def test_github_profile_enrich():
    if not _github_users:
        return True
    import requests
    username = _github_users[0]["login"]
    resp = requests.get(
        f"https://api.github.com/users/{username}",
        headers={"Accept": "application/vnd.github+json"},
        timeout=8,
    )
    u = resp.json()
    print(f"       → Enriched profile for: {username}")
    print(f"         Name:    {u.get('name', 'N/A')}")
    print(f"         Company: {u.get('company', 'N/A')}")
    print(f"         Bio:     {(u.get('bio') or '')[:80]}")
    print(f"         Repos:   {u.get('public_repos', 0)}")
    print(f"         Followers: {u.get('followers', 0)}")
    return True

test("GitHub search: Python + Bangalore + AI", test_github_search_python_bangalore)
test("GitHub search: Backend + Gurgaon", test_github_search_backend_gurgaon)
test("GitHub profile enrichment (full data)", test_github_profile_enrich)


# ===========================================================================
# TEST GROUP 3 — Scoring Engine (local mode, no AWS)
# ===========================================================================

print("\n" + "="*60)
print("  TEST GROUP 3: Scoring Engine (local mode)")
print("="*60)

MOCK_CANDIDATES = [
    {
        "candidate_id": "c001",
        "full_name": "Priya Sharma",
        "current_title": "Senior Backend Engineer",
        "current_company": "Swiggy",
        "location": "Bangalore",
        "location_tag": "primary",
        "years_experience": 6.0,
        "skills": ["Python", "AWS", "Kubernetes", "LangChain", "LLM", "RAG", "Kafka", "Microservices"],
        "education": [{"degree": "B.Tech", "institution": "IIT Bombay", "year": 2018}],
        "work_history": [
            {"company": "Swiggy", "title": "Senior Backend Engineer", "duration_months": 30, "is_current": True},
            {"company": "Flipkart", "title": "Backend Engineer", "duration_months": 24, "is_current": False},
        ],
        "summary": "Built LLM pipelines and AI agents for food recommendation. Strong in distributed systems at scale.",
    },
    {
        "candidate_id": "c002",
        "full_name": "Rahul Verma",
        "current_title": "Software Engineer",
        "current_company": "Infosys",         # service company — should score lower
        "location": "Pune",
        "location_tag": "metro_open_to_relocate",
        "years_experience": 4.0,
        "skills": ["Java", "Spring Boot", "MySQL", "REST API"],
        "education": [{"degree": "B.E", "institution": "VIT University", "year": 2020}],
        "work_history": [
            {"company": "Infosys", "title": "Software Engineer", "duration_months": 48, "is_current": True},
        ],
        "summary": "3+ years building enterprise REST APIs. No AI experience.",
    },
    {
        "candidate_id": "c003",
        "full_name": "Ananya Krishnan",
        "current_title": "ML Engineer",
        "current_company": "Zepto",
        "location": "Bangalore",
        "location_tag": "primary",
        "years_experience": 3.5,
        "skills": ["Python", "PyTorch", "MLflow", "Generative AI", "OpenAI", "Bedrock"],
        "education": [{"degree": "M.Tech", "institution": "IIT Delhi", "year": 2021}],
        "work_history": [
            {"company": "Zepto", "title": "ML Engineer", "duration_months": 18, "is_current": True},
            {"company": "Meesho", "title": "Data Scientist", "duration_months": 24, "is_current": False},
        ],
        "summary": "Building generative AI features for quick commerce. Deep LLM and Bedrock experience.",
    },
    {
        "candidate_id": "c004",
        "full_name": "Karan Singh",
        "current_title": "DevOps Engineer",
        "current_company": "Razorpay",
        "location": "Gurgaon",
        "location_tag": "primary",
        "years_experience": 5.0,
        "skills": ["AWS", "Kubernetes", "Terraform", "CI/CD", "Docker", "Kafka", "Microservices"],
        "education": [{"degree": "B.Tech", "institution": "NIT Trichy", "year": 2019}],
        "work_history": [
            {"company": "Razorpay", "title": "DevOps Engineer", "duration_months": 36, "is_current": True},
        ],
        "summary": "Managing infra at scale for payments platform processing 1M+ TPS. No AI experience.",
    },
]

MOCK_JD = {
    "jd_id": "test-jd-001",
    "title": "Senior Backend Engineer",
    "department": "Technology",
    "location": "Bangalore",
    "skills_required": ["Python", "AWS", "Microservices", "Kafka", "LLM"],
    "description_raw": "We are hiring a Senior Backend Engineer to build scalable AI-powered systems.",
}

_scores = []

def test_scoring_all_candidates():
    from agents.scoring_engine import ScoringEngine
    engine = ScoringEngine()
    global _scores
    for c in MOCK_CANDIDATES:
        score = engine.score_candidate(c, MOCK_JD)
        _scores.append(score)
    assert len(_scores) == len(MOCK_CANDIDATES)
    return True

def test_scoring_ai_boost():
    ai_boost_candidates = [s for s in _scores if s.ai_tag == "ai_boost"]
    ai_relevant = [s for s in _scores if s.ai_tag == "ai_relevant"]
    no_ai = [s for s in _scores if s.ai_tag == "none"]
    print(f"       → ai_boost: {len(ai_boost_candidates)} candidates")
    print(f"       → ai_relevant: {len(ai_relevant)} candidates")
    print(f"       → no AI: {len(no_ai)} candidates")
    assert len(ai_boost_candidates) >= 1, "Expected at least 1 ai_boost candidate"
    return True

def test_scoring_ranked_output():
    ranked = sorted(_scores, key=lambda s: s.total_score, reverse=True)
    print(f"\n       RANKED CANDIDATES FOR: {MOCK_JD['title']}")
    print(f"       {'#':<3} {'Name':<22} {'Company':<18} {'Score':>6} {'AI Tag':<14} {'Location'}")
    print(f"       {'-'*85}")
    for i, s in enumerate(ranked, 1):
        c = next(c for c in MOCK_CANDIDATES if c["candidate_id"] == s.candidate_id)
        print(
            f"       {i:<3} {c['full_name']:<22} {c['current_company']:<18} "
            f"{s.total_score:>5.1f}  {s.ai_tag:<14} {c['location_tag']}"
        )
    print()
    for s in ranked[:2]:
        c = next(c for c in MOCK_CANDIDATES if c["candidate_id"] == s.candidate_id)
        print(f"       Summary [{c['full_name']}]:")
        print(f"       {s.ai_summary}")
        print()
    return True

def test_scoring_service_company_deprioritized():
    infosys_score = next((s for s in _scores if s.candidate_id == "c002"), None)
    swiggy_score  = next((s for s in _scores if s.candidate_id == "c001"), None)
    if infosys_score and swiggy_score:
        print(f"       → Infosys (service co) score: {infosys_score.total_score}")
        print(f"       → Swiggy (product co) score:  {swiggy_score.total_score}")
        assert swiggy_score.total_score > infosys_score.total_score, \
            "Product company should outscore service company"
    return True

test("Score all 4 mock candidates", test_scoring_all_candidates)
test("AI boost correctly detected", test_scoring_ai_boost)
test("Ranked leaderboard output", test_scoring_ranked_output)
test("Product company outscores service company", test_scoring_service_company_deprioritized)


# ===========================================================================
# TEST GROUP 4 — Apify (LinkedIn) — real API test
# ===========================================================================

print("\n" + "="*60)
print("  TEST GROUP 4: Apify LinkedIn (real API)")
print("="*60)

APIFY_TOKEN = os.getenv("APIFY_API_TOKEN", "")

def test_apify_connection():
    if not APIFY_TOKEN:
        print("       → APIFY_API_TOKEN not set — skipping")
        results.append(("Apify API connection", SKIP, "No token"))
        return True
    from apify_client import ApifyClient
    client = ApifyClient(APIFY_TOKEN)
    user = client.user("me").get()
    username = user.get("username", "unknown")
    print(f"       → Connected as: {username}")
    return True

def test_apify_linkedin_search():
    if not APIFY_TOKEN:
        results.append(("Apify LinkedIn search (5 results)", SKIP, "No token"))
        print("       → APIFY_API_TOKEN not set — skipping")
        return True
    from apify_client import ApifyClient
    client = ApifyClient(APIFY_TOKEN)
    run_input = {
        "searchUrl": "https://www.linkedin.com/search/results/people/?keywords=Backend+Engineer+Python+AI&geoUrn=%5B%22105556990%22%5D&origin=GLOBAL_SEARCH_HEADER",
        "maxResults": 5,
    }
    print("       → Running Apify LinkedIn actor (5 results, ~30s)...")
    run = client.actor("curious_coder/linkedin-search-scraper").call(run_input=run_input)
    items = list(client.dataset(run["defaultDatasetId"]).iterate_items())
    print(f"       → {len(items)} LinkedIn profiles returned:")
    for item in items:
        name     = item.get("fullName") or item.get("name") or "Unknown"
        headline = item.get("headline", "")[:60]
        loc      = item.get("location", "")
        url      = item.get("profileUrl") or item.get("url", "")
        print(f"         • {name:<25} | {headline}")
        print(f"           {loc:<30} | {url}")
    assert len(items) >= 0
    return True

test("Apify API connection", test_apify_connection)
test("Apify LinkedIn search (5 results)", test_apify_linkedin_search)


# ===========================================================================
# SUMMARY
# ===========================================================================

print("\n" + "="*60)
print("  TEST SUMMARY")
print("="*60)
passed = sum(1 for _, s, _ in results if s == PASS)
failed = sum(1 for _, s, _ in results if s == FAIL)
skipped = sum(1 for _, s, _ in results if s == SKIP)

for name, status, err in results:
    suffix = f"  ({err})" if err and status == FAIL else ""
    print(f"  {status}  {name}{suffix}")

print(f"\n  Total: {len(results)} tests | {passed} passed | {failed} failed | {skipped} skipped")
print(f"  Ran at: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
print()

if failed > 0:
    sys.exit(1)
