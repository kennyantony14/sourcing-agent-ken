"""
lambda_app.py — FastAPI wrapped with Mangum for AWS Lambda + API Gateway.
This is the backend handler for Amplify full-stack or standalone Lambda deploy.

Deploy steps:
  1. pip install mangum in your Lambda layer
  2. Set handler to: lambda_app.handler
  3. Set env var LOCAL_MODE=false
  4. Set env var APIFY_API_TOKEN from SSM (or directly)
"""
import sys, os

# Ensure agents/ is importable inside Lambda
sys.path.insert(0, os.path.dirname(__file__))

# Must be false in production — enables DynamoDB, SQS, Bedrock
os.environ.setdefault("LOCAL_MODE", "false")

from api_server import app

try:
    from mangum import Mangum
    handler = Mangum(app, lifespan="off")
except ImportError:
    # Fallback if mangum not installed (local testing)
    handler = None
    print("[lambda_app] mangum not installed — Lambda handler unavailable")
