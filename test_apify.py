"""
Quick local test to validate Apify LinkedIn sourcing works.
Run: python test_apify.py

Set your token first:
  Windows: $env:APIFY_API_TOKEN = "apify_api_XXXX"
  Mac/Linux: export APIFY_API_TOKEN="apify_api_XXXX"
"""
import os
from apify_client import ApifyClient

APIFY_TOKEN = os.getenv("APIFY_API_TOKEN", "")

if not APIFY_TOKEN:
    print("ERROR: Set APIFY_API_TOKEN environment variable first.")
    print("  Windows PowerShell: $env:APIFY_API_TOKEN = 'apify_api_XXXX'")
    exit(1)

def test_connection():
    """Test that the Apify token is valid."""
    client = ApifyClient(APIFY_TOKEN)
    user = client.user("me").get()
    print(f"Connected as: {user.get('username')} | Plan: {user.get('plan', {}).get('id')}")
    print(f"Available credits: ${user.get('plan', {}).get('monthlyUsageCreditsUsd', 0)}")
    return True

def test_linkedin_search():
    """Run a small LinkedIn search for a backend engineer in Bangalore."""
    client = ApifyClient(APIFY_TOKEN)

    test_jd = {
        "title": "Backend Engineer",
        "skills_required": ["Python", "AWS", "Microservices"],
    }

    search_url = (
        "https://www.linkedin.com/search/results/people/"
        "?keywords=Backend+Engineer+Python+AWS"
        "&origin=GLOBAL_SEARCH_HEADER"
    )

    print(f"\nRunning LinkedIn search actor...")
    print(f"Search URL: {search_url}")

    run_input = {
        "searchUrl": search_url,
        "maxResults": 5,        # Keep small for test — costs credits
    }

    run = client.actor("curious_coder/linkedin-search-scraper").call(run_input=run_input)
    items = list(client.dataset(run["defaultDatasetId"]).iterate_items())

    print(f"\nFound {len(items)} candidates:\n")
    for i, item in enumerate(items, 1):
        name     = item.get("fullName", item.get("name", "Unknown"))
        headline = item.get("headline", "")
        location = item.get("location", "")
        url      = item.get("profileUrl", item.get("url", ""))
        print(f"  {i}. {name}")
        print(f"     Headline: {headline}")
        print(f"     Location: {location}")
        print(f"     LinkedIn: {url}")
        print()

    return items

if __name__ == "__main__":
    print("=" * 60)
    print("  Apify LinkedIn Sourcing — Connection Test")
    print("=" * 60)

    print("\n[1] Testing API connection...")
    test_connection()

    print("\n[2] Testing LinkedIn search (5 results)...")
    results = test_linkedin_search()

    print(f"\nTest complete. {len(results)} profiles returned.")
    print("If you see real names above, Apify is working correctly.")
