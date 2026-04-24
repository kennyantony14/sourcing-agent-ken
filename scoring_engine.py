"""
agents/scoring_engine.py
Scores each candidate against the JD using:
  - Skill match    (45%)
  - Education tier (20%)
  - Company tier   (25%)
  - Scale signal   (10%)

Uses Claude via AWS Bedrock for intelligent semantic scoring.
Stores scores in DynamoDB and returns ranked batches of 10.
"""
import json
import re
import boto3
from dataclasses import dataclass, asdict
from typing import List, Dict, Optional, Tuple
from datetime import datetime, timezone

from config import CONFIG


@dataclass
class CandidateScore:
    score_id: str                      # f"{jd_id}#{candidate_id}"
    candidate_id: str
    jd_id: str
    total_score: float                 # 0-100
    skill_score: float
    education_score: float
    company_score: float
    scale_score: float
    skill_matches: List[str]           # matched skills
    missing_skills: List[str]          # skills not found
    company_tier: int                  # 1=top, 2=mid, 3=startup, 0=unknown
    education_tier: int
    ai_summary: str                    # 2-line AI summary for recruiter
    scored_at: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


# ---------------------------------------------------------------------------
# Bedrock Claude client
# ---------------------------------------------------------------------------

class BedrockScorer:
    def __init__(self):
        self.bedrock = boto3.client(
            "bedrock-runtime",
            region_name=CONFIG.aws_region
        )
        self.model_id = CONFIG.bedrock_model_id

    def invoke(self, prompt: str, max_tokens: int = 1024) -> str:
        body = {
            "anthropic_version": "bedrock-2023-05-31",
            "max_tokens": max_tokens,
            "messages": [{"role": "user", "content": prompt}],
        }
        try:
            resp = self.bedrock.invoke_model(
                modelId     = self.model_id,
                body        = json.dumps(body),
                contentType = "application/json",
                accept      = "application/json",
            )
            result = json.loads(resp["body"].read())
            return result["content"][0]["text"]
        except Exception as e:
            print(f"[Bedrock] Invoke error: {e}")
            return ""


# ---------------------------------------------------------------------------
# Scoring logic
# ---------------------------------------------------------------------------

class ScoringEngine:
    def __init__(self):
        self.bedrock = BedrockScorer()

    # ── Skill score ────────────────────────────────────────────────────────
    def score_skills(
        self,
        candidate_skills: List[str],
        required_skills: List[str],
        description: str
    ) -> Tuple[float, List[str], List[str]]:
        """
        Hybrid scoring:
        - Exact/fuzzy match for listed skills (fast)
        - Claude for semantic skill reasoning (accurate)
        Returns (score 0-100, matched, missing)
        """
        if not required_skills:
            return 50.0, [], []

        c_skills_lower = {s.lower() for s in candidate_skills}
        matched, missing = [], []

        for req in required_skills:
            req_lower = req.lower()
            if any(req_lower in cs or cs in req_lower for cs in c_skills_lower):
                matched.append(req)
            else:
                missing.append(req)

        # Use Claude for semantic enrichment when skills list is sparse
        ai_bonus = 0.0
        if len(matched) < len(required_skills) * 0.5 and description:
            prompt = _skill_prompt(candidate_skills, required_skills, description)
            ai_text = self.bedrock.invoke(prompt, max_tokens=300)
            ai_bonus = _parse_ai_skill_bonus(ai_text)

        base_score = (len(matched) / len(required_skills)) * 100
        final = min(100.0, base_score + ai_bonus)
        return round(final, 1), matched, missing

    # ── Education score ────────────────────────────────────────────────────
    def score_education(self, education: List[dict]) -> Tuple[float, int]:
        """Returns (score 0-100, tier 1/2/3)."""
        if not education:
            return 30.0, 3

        best_tier = 3
        for ed in education:
            institution = ed.get("institution", "").strip()
            degree      = ed.get("degree", "").lower()

            tier1_match = any(t.lower() in institution.lower() for t in CONFIG.tier1_universities)
            if tier1_match:
                best_tier = min(best_tier, 1)
            elif institution:
                best_tier = min(best_tier, 2)

            # Degree weighting
            if "phd" in degree or "doctor" in degree:
                return 100.0, best_tier
            if "master" in degree or "mba" in degree or "m.tech" in degree:
                return (95.0 if best_tier == 1 else 80.0), best_tier
            if "bachelor" in degree or "b.tech" in degree or "b.e" in degree:
                return (85.0 if best_tier == 1 else 65.0), best_tier

        score_map = {1: 85.0, 2: 65.0, 3: 45.0}
        return score_map[best_tier], best_tier

    # ── Company score ──────────────────────────────────────────────────────
    def score_company(self, work_history: List[dict]) -> Tuple[float, int]:
        """Score based on best company worked at."""
        best_tier = 3
        for job in work_history:
            company = job.get("company", "")
            t1 = any(t.lower() in company.lower() for t in CONFIG.tier1_companies)
            t2 = any(t.lower() in company.lower() for t in CONFIG.tier2_companies)
            if t1:
                best_tier = min(best_tier, 1)
            elif t2:
                best_tier = min(best_tier, 2)

        score_map = {1: 95.0, 2: 75.0, 3: 50.0}
        return score_map[best_tier], best_tier

    # ── Scale score ────────────────────────────────────────────────────────
    def score_scale(self, work_history: List[dict], years_experience: float) -> float:
        """
        Signals of scale: worked at companies with 1000+ employees,
        tenure suggests exposure to growth-stage challenges.
        """
        # Simple heuristic: tenure > 1 year at tier-1 = strong scale signal
        tier1_months = sum(
            j.get("duration_months", 0)
            for j in work_history
            if any(t.lower() in j.get("company", "").lower() for t in CONFIG.tier1_companies)
        )
        if tier1_months >= 24:
            return 90.0
        elif tier1_months >= 12:
            return 70.0
        elif years_experience >= 5:
            return 55.0
        return 35.0

    # ── AI summary ─────────────────────────────────────────────────────────
    def generate_summary(
        self,
        candidate: dict,
        jd: dict,
        scores: dict
    ) -> str:
        """2-sentence recruiter summary from Claude."""
        prompt = _summary_prompt(candidate, jd, scores)
        text = self.bedrock.invoke(prompt, max_tokens=150)
        return text.strip()[:400]

    # ── Full scoring ───────────────────────────────────────────────────────
    def score_candidate(
        self,
        candidate: dict,
        jd: dict
    ) -> CandidateScore:
        skill_score, matched, missing = self.score_skills(
            candidate.get("skills", []),
            jd.get("skills_required", []),
            jd.get("description_raw", ""),
        )
        edu_score, edu_tier     = self.score_education(candidate.get("education", []))
        company_score, co_tier  = self.score_company(candidate.get("work_history", []))
        scale_score             = self.score_scale(
            candidate.get("work_history", []),
            candidate.get("years_experience", 0)
        )

        total = (
            skill_score   * CONFIG.weight_skills   +
            edu_score     * CONFIG.weight_education +
            company_score * CONFIG.weight_company   +
            scale_score   * CONFIG.weight_scale
        )

        scores_dict = {
            "skill": skill_score, "education": edu_score,
            "company": company_score, "scale": scale_score, "total": total
        }
        summary = self.generate_summary(candidate, jd, scores_dict)

        return CandidateScore(
            score_id       = f"{jd['jd_id']}#{candidate['candidate_id']}",
            candidate_id   = candidate["candidate_id"],
            jd_id          = jd["jd_id"],
            total_score    = round(total, 1),
            skill_score    = skill_score,
            education_score= edu_score,
            company_score  = company_score,
            scale_score    = scale_score,
            skill_matches  = matched,
            missing_skills = missing,
            company_tier   = co_tier,
            education_tier = edu_tier,
            ai_summary     = summary,
            scored_at      = datetime.now(timezone.utc).isoformat(),
        )


# ---------------------------------------------------------------------------
# Score store + batch retrieval
# ---------------------------------------------------------------------------

class ScoreStore:
    def __init__(self):
        self.ddb = boto3.resource("dynamodb", region_name=CONFIG.aws_region)
        self.table = self.ddb.Table(CONFIG.dynamodb_scores_table)

    def save(self, score: CandidateScore) -> None:
        self.table.put_item(Item=score.to_dict())

    def get_top_batch(
        self,
        jd_id: str,
        batch_number: int = 1,
        filter_by: str = "total",       # total | skill | education | company | scale
        batch_size: int = CONFIG.batch_size
    ) -> List[dict]:
        """
        Returns a ranked batch of 10 candidates for a given JD.
        filter_by lets the recruiter pivot the ranking criterion.
        """
        from boto3.dynamodb.conditions import Key
        resp = self.table.query(
            IndexName              = "jd_id-total_score-index",
            KeyConditionExpression = Key("jd_id").eq(jd_id),
            ScanIndexForward       = False,       # descending score
        )
        all_scores = resp.get("Items", [])

        # Re-sort by the requested dimension
        sort_key = f"{filter_by}_score" if filter_by != "total" else "total_score"
        all_scores.sort(key=lambda x: float(x.get(sort_key, 0)), reverse=True)

        start = (batch_number - 1) * batch_size
        return all_scores[start: start + batch_size]

    def get_batches_by_dimension(
        self,
        jd_id: str,
        batch_size: int = CONFIG.batch_size
    ) -> Dict[str, List[dict]]:
        """
        Returns 4 batches — one per scoring dimension.
        Useful for side-by-side recruiter review.
        """
        return {
            "top_by_skill":     self.get_top_batch(jd_id, filter_by="skill"),
            "top_by_education": self.get_top_batch(jd_id, filter_by="education"),
            "top_by_company":   self.get_top_batch(jd_id, filter_by="company"),
            "top_by_scale":     self.get_top_batch(jd_id, filter_by="scale"),
        }


# ---------------------------------------------------------------------------
# Prompts
# ---------------------------------------------------------------------------

def _skill_prompt(candidate_skills, required_skills, description):
    return f"""You are a technical recruiter assistant.

Candidate skills: {', '.join(candidate_skills[:30])}
Required skills:  {', '.join(required_skills)}
JD excerpt:       {description[:600]}

Some required skills may be implied or closely related to what the candidate has listed.
Return a JSON object: {{"semantic_match_bonus": <integer 0-25>, "reasoning": "<one sentence>"}}
Only return JSON, no other text."""


def _parse_ai_skill_bonus(text: str) -> float:
    try:
        data = json.loads(text)
        return float(data.get("semantic_match_bonus", 0))
    except Exception:
        match = re.search(r'"semantic_match_bonus"\s*:\s*(\d+)', text)
        return float(match.group(1)) if match else 0.0


def _summary_prompt(candidate, jd, scores):
    return f"""You are a recruiter assistant. Write exactly 2 sentences (max 80 words total) 
summarizing why this candidate is or isn't a strong fit for the role.
Be specific about their strongest signal and the key gap (if any).

Role: {jd.get('title')} at {jd.get('department')}
Candidate: {candidate.get('full_name')}, {candidate.get('years_experience')} yrs exp, 
  currently {candidate.get('current_title')} at {candidate.get('current_company')}
Scores: skill={scores['skill']:.0f}/100, edu={scores['education']:.0f}/100, 
  company={scores['company']:.0f}/100, scale={scores['scale']:.0f}/100
Top matched skills: {', '.join(candidate.get('skills', [])[:6])}

Return only the 2-sentence summary, no preamble."""
