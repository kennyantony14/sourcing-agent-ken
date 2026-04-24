"""
agents/jd_fetcher.py
Fetches job descriptions from:
  1. Lenskart careers page (HTML scraping)
  2. Recruitee platform (REST API)

Returns a list of normalized JobDescription objects stored in DynamoDB.
"""
import json
import hashlib
import requests
import boto3
from bs4 import BeautifulSoup
from dataclasses import dataclass, asdict, field
from typing import List, Optional
from datetime import datetime, timezone

from config import CONFIG


@dataclass
class JobDescription:
    jd_id: str
    title: str
    department: str
    location: str
    employment_type: str          # full-time / contract / intern
    description_raw: str
    skills_required: List[str] = field(default_factory=list)
    experience_min: int = 0
    experience_max: int = 20
    education_required: str = ""
    remote_ok: bool = False
    source: str = "lenskart"      # lenskart | recruitee
    posted_at: str = ""
    fetched_at: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


# ---------------------------------------------------------------------------
# Lenskart scraper
# ---------------------------------------------------------------------------

class LenskartFetcher:
    BASE_URL = CONFIG.lenskart_careers_url
    HEADERS = {
        "User-Agent": (
            "Mozilla/5.0 (compatible; CandidateSourcingBot/1.0; "
            "+https://lenskart.com)"
        )
    }

    def fetch_all(self) -> List[JobDescription]:
        try:
            resp = requests.get(self.BASE_URL, headers=self.HEADERS, timeout=15)
            resp.raise_for_status()
        except requests.RequestException as e:
            print(f"[Lenskart] HTTP error: {e}")
            return []

        soup = BeautifulSoup(resp.text, "html.parser")
        jobs = []

        # Selectors — update if Lenskart redesigns their page
        for card in soup.select(".job-listing, .career-item, [data-job-id]"):
            title_el = card.select_one(".job-title, h2, h3")
            dept_el  = card.select_one(".department, .job-dept")
            loc_el   = card.select_one(".location, .job-location")
            link_el  = card.select_one("a[href]")

            if not title_el:
                continue

            title = title_el.get_text(strip=True)
            dept  = dept_el.get_text(strip=True) if dept_el else "General"
            loc   = loc_el.get_text(strip=True)  if loc_el  else "India"
            href  = link_el["href"] if link_el else ""

            description = self._fetch_jd_detail(href) if href else title

            jd = JobDescription(
                jd_id     = _make_id(f"lenskart-{title}-{loc}"),
                title     = title,
                department= dept,
                location  = loc,
                employment_type="full-time",
                description_raw=description,
                source    = "lenskart",
                posted_at = datetime.now(timezone.utc).isoformat(),
                fetched_at= datetime.now(timezone.utc).isoformat(),
            )
            jobs.append(jd)

        print(f"[Lenskart] Fetched {len(jobs)} JDs")
        return jobs

    def _fetch_jd_detail(self, href: str) -> str:
        try:
            url = href if href.startswith("http") else f"https://lenskart.com{href}"
            resp = requests.get(url, headers=self.HEADERS, timeout=10)
            soup = BeautifulSoup(resp.text, "html.parser")
            body = soup.select_one(".job-description, .jd-content, article")
            return body.get_text(separator="\n", strip=True) if body else ""
        except Exception:
            return ""


# ---------------------------------------------------------------------------
# Recruitee API fetcher
# ---------------------------------------------------------------------------

class RecruiteeFetcher:
    BASE_URL = "https://api.recruitee.com/c/{company_id}"

    def __init__(self):
        self.company_id = CONFIG.recruitee_company_id
        self.token = CONFIG.recruitee_api_token
        self.base = self.BASE_URL.format(company_id=self.company_id)
        self.session = requests.Session()
        self.session.headers.update({
            "Authorization": f"Bearer {self.token}",
            "Content-Type": "application/json",
        })

    def fetch_all(self) -> List[JobDescription]:
        try:
            resp = self.session.get(f"{self.base}/offers", timeout=15)
            resp.raise_for_status()
            data = resp.json()
        except requests.RequestException as e:
            print(f"[Recruitee] API error: {e}")
            return []

        jobs = []
        for offer in data.get("offers", []):
            jd = JobDescription(
                jd_id     = _make_id(f"recruitee-{offer.get('id', '')}"),
                title     = offer.get("title", ""),
                department= offer.get("department", "General"),
                location  = offer.get("location", "India"),
                employment_type=offer.get("employment_type_code", "full_time"),
                description_raw=offer.get("description", ""),
                remote_ok = offer.get("remote", False),
                source    = "recruitee",
                posted_at = offer.get("published_at", ""),
                fetched_at= datetime.now(timezone.utc).isoformat(),
            )
            jobs.append(jd)

        print(f"[Recruitee] Fetched {len(jobs)} JDs")
        return jobs

    def fetch_single(self, offer_id: str) -> Optional[JobDescription]:
        try:
            resp = self.session.get(f"{self.base}/offers/{offer_id}", timeout=10)
            resp.raise_for_status()
            offer = resp.json().get("offer", {})
            return JobDescription(
                jd_id     = _make_id(f"recruitee-{offer_id}"),
                title     = offer.get("title", ""),
                department= offer.get("department", "General"),
                location  = offer.get("location", "India"),
                employment_type=offer.get("employment_type_code", "full_time"),
                description_raw=offer.get("description", ""),
                remote_ok = offer.get("remote", False),
                source    = "recruitee",
                posted_at = offer.get("published_at", ""),
                fetched_at= datetime.now(timezone.utc).isoformat(),
            )
        except Exception as e:
            print(f"[Recruitee] Error fetching offer {offer_id}: {e}")
            return None


# ---------------------------------------------------------------------------
# DynamoDB persistence
# ---------------------------------------------------------------------------

class JDStore:
    def __init__(self):
        self.ddb = boto3.resource("dynamodb", region_name=CONFIG.aws_region)
        self.table = self.ddb.Table(CONFIG.dynamodb_jd_table)

    def save(self, jd: JobDescription) -> None:
        self.table.put_item(Item=jd.to_dict())

    def save_batch(self, jds: List[JobDescription]) -> None:
        with self.table.batch_writer() as batch:
            for jd in jds:
                batch.put_item(Item=jd.to_dict())
        print(f"[JDStore] Saved {len(jds)} JDs")

    def get_all_active(self) -> List[dict]:
        resp = self.table.scan()
        return resp.get("Items", [])

    def get_by_id(self, jd_id: str) -> Optional[dict]:
        resp = self.table.get_item(Key={"jd_id": jd_id})
        return resp.get("Item")


# ---------------------------------------------------------------------------
# Helper
# ---------------------------------------------------------------------------

def _make_id(text: str) -> str:
    return hashlib.md5(text.encode()).hexdigest()[:16]


def fetch_and_store_all_jds() -> List[JobDescription]:
    """
    Entry-point called by the Lambda or Step Function.
    Fetches JDs from both sources, merges, deduplicates, and stores.
    """
    lenskart_jds  = LenskartFetcher().fetch_all()
    recruitee_jds = RecruiteeFetcher().fetch_all()
    all_jds = lenskart_jds + recruitee_jds

    # Deduplicate by title similarity
    seen_titles = set()
    unique_jds = []
    for jd in all_jds:
        key = jd.title.lower().strip()
        if key not in seen_titles:
            seen_titles.add(key)
            unique_jds.append(jd)

    JDStore().save_batch(unique_jds)
    return unique_jds
