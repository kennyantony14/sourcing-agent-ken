"""
lambda_handlers.py
AWS Lambda entry points for each agent stage.

4 functions deployed as separate Lambda handlers:
  1. handler_fetch_jds        — triggered by EventBridge (scheduled)
  2. handler_source_candidates— triggered by Step Functions per JD
  3. handler_score_candidate  — triggered by SQS (batch of 1)
  4. handler_get_batch        — triggered by API Gateway (GET /batches)
"""
import json
import os
import sys
import boto3

# Make sibling directories importable inside Lambda
sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "agents"))

from agents.jd_fetcher        import fetch_and_store_all_jds, JDStore
from agents.candidate_sourcer import source_candidates_for_jd
from agents.scoring_engine    import ScoringEngine, ScoreStore
from config import CONFIG


# ---------------------------------------------------------------------------
# 1. Fetch JDs — runs every 6 hrs via EventBridge
# ---------------------------------------------------------------------------

def handler_fetch_jds(event, context):
    """
    EventBridge rule: rate(6 hours)
    Fetches JDs from Lenskart + Recruitee, stores in DynamoDB,
    then fans out to the Step Function for each JD.
    """
    print("[Lambda] handler_fetch_jds invoked")
    jds = fetch_and_store_all_jds()

    sfn = boto3.client("stepfunctions", region_name=CONFIG.aws_region)
    state_machine_arn = os.environ.get("STATE_MACHINE_ARN", "")

    started = 0
    for jd in jds:
        if state_machine_arn:
            sfn.start_execution(
                stateMachineArn=state_machine_arn,
                name=f"sourcing-{jd.jd_id}-{int(__import__('time').time())}",
                input=json.dumps({"jd_id": jd.jd_id, "jd": jd.to_dict()}),
            )
            started += 1

    return {
        "statusCode": 200,
        "body": {
            "jds_fetched": len(jds),
            "executions_started": started,
        }
    }


# ---------------------------------------------------------------------------
# 2. Source candidates — called per JD by Step Functions
# ---------------------------------------------------------------------------

def handler_source_candidates(event, context):
    """
    Input:  {"jd_id": "...", "jd": {...}}
    Output: {"jd_id": "...", "candidates_queued": N}
    """
    jd = event.get("jd")
    if not jd:
        jd_id = event.get("jd_id")
        jd = JDStore().get_by_id(jd_id) if jd_id else None

    if not jd:
        return {"statusCode": 400, "error": "No JD provided"}

    print(f"[Lambda] Sourcing candidates for JD: {jd.get('title')}")
    candidates = source_candidates_for_jd(jd)

    return {
        "statusCode": 200,
        "jd_id":             jd["jd_id"],
        "candidates_queued": len(candidates),
    }


# ---------------------------------------------------------------------------
# 3. Score candidate — triggered by SQS
# ---------------------------------------------------------------------------

def handler_score_candidate(event, context):
    """
    SQS trigger: batch size = 1 for reliable error isolation.
    Each message: {"candidate": {...}, "jd_id": "..."}
    """
    engine = ScoringEngine()
    store  = ScoreStore()
    jd_store = JDStore()
    results = []

    for record in event.get("Records", []):
        try:
            message = json.loads(record["body"])
            candidate = message["candidate"]
            jd_id     = message["jd_id"]

            jd = jd_store.get_by_id(jd_id)
            if not jd:
                print(f"[Lambda] JD not found: {jd_id}")
                continue

            score = engine.score_candidate(candidate, jd)
            store.save(score)
            results.append({
                "candidate_id": candidate["candidate_id"],
                "total_score":  score.total_score,
            })
            print(
                f"[Lambda] Scored {candidate.get('full_name')} → "
                f"{score.total_score}/100 for JD {jd_id}"
            )
        except Exception as e:
            print(f"[Lambda] Score error: {e}")
            raise     # let SQS retry

    return {"statusCode": 200, "scored": results}


# ---------------------------------------------------------------------------
# 4. Get batch — API Gateway GET /batches?jd_id=...&batch=1&dimension=total
# ---------------------------------------------------------------------------

def handler_get_batch(event, context):
    """
    REST API: GET /batches
    Query params:
      jd_id     — required
      batch     — page number (default 1)
      dimension — total | skill | education | company | scale
      mode      — single | all_dimensions (returns 4 batches at once)
    """
    params   = event.get("queryStringParameters") or {}
    jd_id    = params.get("jd_id", "")
    batch    = int(params.get("batch", 1))
    dimension= params.get("dimension", "total")
    mode     = params.get("mode", "single")

    if not jd_id:
        return _api_response(400, {"error": "jd_id is required"})

    store = ScoreStore()

    if mode == "all_dimensions":
        batches = store.get_batches_by_dimension(jd_id)
        payload = {
            "jd_id":   jd_id,
            "batches": batches,
        }
    else:
        candidates = store.get_top_batch(jd_id, batch_number=batch, filter_by=dimension)
        payload = {
            "jd_id":     jd_id,
            "batch":     batch,
            "dimension": dimension,
            "count":     len(candidates),
            "candidates": _format_for_api(candidates),
        }

    return _api_response(200, payload)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _api_response(status: int, body: dict) -> dict:
    return {
        "statusCode": status,
        "headers": {
            "Content-Type":                 "application/json",
            "Access-Control-Allow-Origin":  "*",
        },
        "body": json.dumps(body, default=str),
    }

def _format_for_api(candidates: list) -> list:
    """Trim DynamoDB Decimal types and flatten for API consumers."""
    import decimal
    def fix(obj):
        if isinstance(obj, decimal.Decimal):
            return float(obj)
        if isinstance(obj, dict):
            return {k: fix(v) for k, v in obj.items()}
        if isinstance(obj, list):
            return [fix(i) for i in obj]
        return obj
    return [fix(c) for c in candidates]
