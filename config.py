"""
config.py — Central configuration for the Candidate Sourcing Agent
Loads from .env for local development; AWS SSM in production.
"""
import os
from dataclasses import dataclass, field
from typing import List

# Load .env file for local development (ignored if not present)
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass


@dataclass
class Config:
    # AWS
    aws_region: str = os.getenv("AWS_REGION", "ap-south-1")
    dynamodb_jd_table: str = os.getenv("DDB_JD_TABLE", "candidate-sourcing-jds")
    dynamodb_candidates_table: str = os.getenv("DDB_CANDIDATES_TABLE", "candidate-sourcing-profiles")
    dynamodb_scores_table: str = os.getenv("DDB_SCORES_TABLE", "candidate-sourcing-scores")
    sqs_queue_url: str = os.getenv("SQS_QUEUE_URL", "")
    bedrock_model_id: str = "anthropic.claude-3-5-sonnet-20241022-v2:0"

    # Recruitee — public API, no auth required for reading jobs
    recruitee_public_api_url: str = "https://lenskartcareers.recruitee.com/api/offers/"
    recruitee_api_token: str = os.getenv("RECRUITEE_API_TOKEN", "")   # only for write-back

    # Apify (LinkedIn sourcing)
    apify_api_token: str = os.getenv("APIFY_API_TOKEN", "")
    # Confirmed working actor — $0.004/profile, 6.7M runs, no cookies needed
    apify_linkedin_profile_actor: str = "harvestapi/linkedin-profile-scraper"

    # GitHub (free public API)
    github_token: str = os.getenv("GITHUB_TOKEN", "")                  # optional, increases rate limit

    # Lenskart careers page (fallback if Recruitee API is down)
    lenskart_careers_url: str = "https://lenskart.com/careers"

    # Sourcing parameters
    batch_size: int = 10
    max_candidates_per_jd: int = 50

    # Scoring weights (must sum to 1.0)
    weight_skills: float = 0.35
    weight_education: float = 0.20
    weight_company: float = 0.25
    weight_scale: float = 0.20

    # AI boost points (additive, capped at 100 total)
    ai_boost_points_agent: int = 15    # Built LLM pipelines, AI agents, RAG
    ai_boost_points_genai: int = 10    # Used LangChain, OpenAI, Bedrock etc.
    ai_boost_points_ml: int = 5        # Classical ML / MLOps

    # Product company Tier 1 — top product-first companies
    tier1_companies: List[str] = field(default_factory=lambda: [
        "Google", "Meta", "Apple", "Microsoft", "Amazon", "Netflix",
        "Flipkart", "Meesho", "Swiggy", "Zomato", "CRED", "Razorpay",
        "PhonePe", "Nykaa", "Myntra", "Paytm", "Ola", "Zepto",
        "Blinkit", "Urban Company", "ShareChat", "Dream11", "Groww",
        "Zerodha", "Slice", "Smallcase", "Porter", "Dunzo", "Lenskart",
        "Postman", "BrowserStack", "Freshworks", "Zoho", "InMobi",
        "Chargebee", "CleverTap", "MoEngage", "Setu", "Sarvam AI",
        "Krutrim", "Artivatic", "Yellow.ai", "Turing", "Agara"
    ])

    # Product company Tier 2 — strong product-first mid-tier
    tier2_companies: List[str] = field(default_factory=lambda: [
        "CaratLane", "Pepperfry", "Manyavar", "Titan", "FirstCry",
        "Mamaearth", "Boat", "Sugar Cosmetics", "Wakefit", "Cure.fit",
        "HealthifyMe", "Ninjacart", "Juspay", "Cashfree", "Khatabook",
        "OkCredit", "Bizongo", "Zetwerk", "Moglix", "Udaan",
        "EarlySalary", "KreditBee", "MoneyView", "Fi Money", "Jar",
        "Learnapp", "Unacademy", "Vedantu", "Scaler", "upGrad"
    ])

    # Service companies to hard-exclude
    service_company_blocklist: List[str] = field(default_factory=lambda: [
        "tcs", "tata consultancy", "infosys", "wipro", "hcl",
        "accenture", "cognizant", "capgemini", "tech mahindra",
        "mphasis", "ltimindtree", "l&t infotech", "hexaware",
        "niit technologies", "mastech", "kpit", "mindtree",
        "persistent systems", "zensar", "cyient", "sonata software",
        "birlasoft", "sasken", "coforge", "firstsource", "wns",
        "genpact", "igate", "patni", "syntel", "infotech enterprises",
        "oracle financial", "ibm india", "hp india", "dell services"
    ])

    # Education tiers
    tier1_universities: List[str] = field(default_factory=lambda: [
        "iit", "iim", "iisc", "bits pilani", "iiit hyderabad",
        "nit trichy", "nit warangal", "nit surathkal", "iiit",
        "stanford", "mit", "harvard", "oxford", "cambridge",
        "cmu", "carnegie mellon", "berkeley", "columbia"
    ])
    tier2_universities: List[str] = field(default_factory=lambda: [
        "nit", "dtu", "nsit", "dce", "vit", "manipal", "srm",
        "psg", "coep", "thapar", "lnm", "daiict", "pes", "rvce",
        "bmsce", "msrit", "nitk", "svnit", "mnnit", "vnit",
        "sgsits", "ssn", "pec", "bms college", "jntu"
    ])

    # Location config
    primary_locations: List[str] = field(default_factory=lambda: [
        "Bangalore", "Bengaluru", "Gurgaon", "Gurugram"
    ])
    secondary_locations: List[str] = field(default_factory=lambda: [
        "Mumbai", "Hyderabad", "Chennai", "Pune", "Delhi", "Kolkata", "Noida"
    ])

    # Local dev mode — skips AWS calls
    local_mode: bool = os.getenv("LOCAL_MODE", "true").lower() == "true"


def load_secrets(config: Config) -> Config:
    """In production, pull secrets from AWS SSM. In local mode, use .env."""
    if config.local_mode:
        # Already loaded from .env by dotenv above
        return config

    try:
        import boto3
        ssm = boto3.client("ssm", region_name=config.aws_region)
        params = ssm.get_parameters(
            Names=[
                "/candidate-sourcing/recruitee-api-token",
                "/candidate-sourcing/apify-api-token",
                "/candidate-sourcing/github-token",
            ],
            WithDecryption=True
        )
        for p in params["Parameters"]:
            if "recruitee" in p["Name"]:
                config.recruitee_api_token = p["Value"]
            if "apify" in p["Name"]:
                config.apify_api_token = p["Value"]
            if "github" in p["Name"]:
                config.github_token = p["Value"]
    except Exception as e:
        print(f"[Config] SSM load failed: {e}. Falling back to env vars.")
    return config


CONFIG = load_secrets(Config())
