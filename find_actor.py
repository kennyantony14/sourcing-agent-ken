"""
find_actor.py — Utility script to search Apify store for LinkedIn actors.
Usage: set APIFY_API_TOKEN in .env, then run: python find_actor.py
"""
import os
from dotenv import load_dotenv
load_dotenv()

from apify_client import ApifyClient

token = os.getenv("APIFY_API_TOKEN", "")
if not token:
    print("ERROR: Set APIFY_API_TOKEN in your .env file")
    exit(1)

client = ApifyClient(token)

print("Searching Apify Store for LinkedIn actors...")
store_page = client.store().list(limit=20, search="linkedin profile")
items = list(store_page)
print(f"Results ({len(items)} actors):")
for a in items:
    username = a.get("username", "")
    name = a.get("name", "")
    title = a.get("title", "")
    print(f"  {username}/{name}  ->  {title}")
