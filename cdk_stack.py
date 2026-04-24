"""
infra/cdk_stack.py
AWS CDK stack for the Candidate Sourcing Agent.
Deploy with:  cdk deploy CandidateSourcingStack

Resources created:
  - 3 DynamoDB tables (jds, candidates, scores)
  - 1 SQS queue (with DLQ)
  - 4 Lambda functions
  - 1 Step Functions state machine
  - 1 EventBridge rule (every 6 hrs)
  - 1 API Gateway REST API
  - 1 SNS topic for recruiter notifications
  - IAM roles + Bedrock permissions
"""
import json
from pathlib import Path
import aws_cdk as cdk
from aws_cdk import (
    Stack, Duration, RemovalPolicy,
    aws_dynamodb  as ddb,
    aws_sqs       as sqs,
    aws_lambda    as lambda_,
    aws_lambda_event_sources as lambda_events,
    aws_stepfunctions as sfn,
    aws_stepfunctions_tasks as sfn_tasks,
    aws_events    as events,
    aws_events_targets as targets,
    aws_apigateway as apigw,
    aws_sns       as sns,
    aws_iam       as iam,
    aws_ssm       as ssm,
)
from constructs import Construct


class CandidateSourcingStack(Stack):

    def __init__(self, scope: Construct, construct_id: str, **kwargs):
        super().__init__(scope, construct_id, **kwargs)

        # ── DynamoDB tables ───────────────────────────────────────────────

        jd_table = ddb.Table(
            self, "JDTable",
            table_name     = "candidate-sourcing-jds",
            partition_key  = ddb.Attribute(name="jd_id", type=ddb.AttributeType.STRING),
            billing_mode   = ddb.BillingMode.PAY_PER_REQUEST,
            removal_policy = RemovalPolicy.RETAIN,
        )

        candidates_table = ddb.Table(
            self, "CandidatesTable",
            table_name     = "candidate-sourcing-profiles",
            partition_key  = ddb.Attribute(name="candidate_id", type=ddb.AttributeType.STRING),
            billing_mode   = ddb.BillingMode.PAY_PER_REQUEST,
            removal_policy = RemovalPolicy.RETAIN,
        )

        scores_table = ddb.Table(
            self, "ScoresTable",
            table_name     = "candidate-sourcing-scores",
            partition_key  = ddb.Attribute(name="score_id",    type=ddb.AttributeType.STRING),
            sort_key       = ddb.Attribute(name="total_score", type=ddb.AttributeType.NUMBER),
            billing_mode   = ddb.BillingMode.PAY_PER_REQUEST,
            removal_policy = RemovalPolicy.RETAIN,
        )
        # GSI for querying by jd_id + score
        scores_table.add_global_secondary_index(
            index_name     = "jd_id-total_score-index",
            partition_key  = ddb.Attribute(name="jd_id",       type=ddb.AttributeType.STRING),
            sort_key       = ddb.Attribute(name="total_score",  type=ddb.AttributeType.NUMBER),
            projection_type= ddb.ProjectionType.ALL,
        )

        # ── SQS + DLQ ─────────────────────────────────────────────────────

        dlq = sqs.Queue(
            self, "CandidateDLQ",
            queue_name      = "candidate-scoring-dlq",
            retention_period= Duration.days(14),
        )

        queue = sqs.Queue(
            self, "CandidateQueue",
            queue_name              = "candidate-scoring-queue",
            visibility_timeout      = Duration.seconds(300),
            dead_letter_queue       = sqs.DeadLetterQueue(
                max_receive_count=3,
                queue=dlq
            ),
        )

        # ── IAM roles ─────────────────────────────────────────────────────

        lambda_role = iam.Role(
            self, "LambdaRole",
            assumed_by=iam.ServicePrincipal("lambda.amazonaws.com"),
            managed_policies=[
                iam.ManagedPolicy.from_aws_managed_policy_name(
                    "service-role/AWSLambdaBasicExecutionRole"
                ),
            ],
        )
        # Bedrock
        lambda_role.add_to_policy(iam.PolicyStatement(
            actions=["bedrock:InvokeModel"],
            resources=["*"],
        ))
        # DynamoDB
        for table in [jd_table, candidates_table, scores_table]:
            table.grant_read_write_data(lambda_role)
        # SQS
        queue.grant_consume_messages(lambda_role)
        queue.grant_send_messages(lambda_role)
        # SSM
        lambda_role.add_to_policy(iam.PolicyStatement(
            actions=["ssm:GetParameters"],
            resources=[f"arn:aws:ssm:{self.region}:{self.account}:parameter/candidate-sourcing/*"],
        ))

        # ── Lambda layer (shared deps) ─────────────────────────────────────

        deps_layer = lambda_.LayerVersion(
            self, "DepsLayer",
            code           = lambda_.Code.from_asset("layer"),
            compatible_runtimes=[lambda_.Runtime.PYTHON_3_12],
            description    = "beautifulsoup4, requests, boto3 extras",
        )

        common_env = {
            "AWS_REGION":           self.region,
            "DDB_JD_TABLE":         jd_table.table_name,
            "DDB_CANDIDATES_TABLE": candidates_table.table_name,
            "DDB_SCORES_TABLE":     scores_table.table_name,
            "SQS_QUEUE_URL":        queue.queue_url,
        }

        # ── Lambda: fetch JDs ──────────────────────────────────────────────

        fetch_jds_fn = lambda_.Function(
            self, "FetchJDsLambda",
            function_name = "candidate-sourcing-fetch-jds",
            runtime       = lambda_.Runtime.PYTHON_3_12,
            code          = lambda_.Code.from_asset("."),
            handler       = "lambda_handlers.handler_fetch_jds",
            role          = lambda_role,
            layers        = [deps_layer],
            environment   = common_env,
            timeout       = Duration.minutes(5),
            memory_size   = 512,
        )

        # ── Lambda: source candidates ──────────────────────────────────────

        source_fn = lambda_.Function(
            self, "SourceCandidatesLambda",
            function_name = "candidate-sourcing-source-candidates",
            runtime       = lambda_.Runtime.PYTHON_3_12,
            code          = lambda_.Code.from_asset("."),
            handler       = "lambda_handlers.handler_source_candidates",
            role          = lambda_role,
            layers        = [deps_layer],
            environment   = common_env,
            timeout       = Duration.minutes(10),
            memory_size   = 1024,
        )

        # ── Lambda: score candidate ────────────────────────────────────────

        score_fn = lambda_.Function(
            self, "ScoreCandidateLambda",
            function_name = "candidate-sourcing-score-candidate",
            runtime       = lambda_.Runtime.PYTHON_3_12,
            code          = lambda_.Code.from_asset("."),
            handler       = "lambda_handlers.handler_score_candidate",
            role          = lambda_role,
            layers        = [deps_layer],
            environment   = common_env,
            timeout       = Duration.seconds(120),
            memory_size   = 512,
        )
        # Wire SQS → scorer Lambda
        score_fn.add_event_source(
            lambda_events.SqsEventSource(queue, batch_size=1)
        )

        # ── Lambda: get batch ──────────────────────────────────────────────

        get_batch_fn = lambda_.Function(
            self, "GetBatchLambda",
            function_name = "candidate-sourcing-get-batch",
            runtime       = lambda_.Runtime.PYTHON_3_12,
            code          = lambda_.Code.from_asset("."),
            handler       = "lambda_handlers.handler_get_batch",
            role          = lambda_role,
            layers        = [deps_layer],
            environment   = common_env,
            timeout       = Duration.seconds(30),
            memory_size   = 256,
        )

        # ── SNS topic ─────────────────────────────────────────────────────

        recruiter_topic = sns.Topic(
            self, "RecruiterTopic",
            topic_name   = "candidate-sourcing-recruiter-notifications",
            display_name = "Lenskart Recruiter Alerts",
        )

        # ── Step Functions state machine ───────────────────────────────────

        sm_def_path = Path(__file__).parent / "state_machine.json"
        sm_def = sm_def_path.read_text()
        sm_def = sm_def.replace(
            "${SourceCandidatesLambdaArn}", source_fn.function_arn
        ).replace(
            "${RecruiterSnsTopicArn}", recruiter_topic.topic_arn
        )

        sfn_role = iam.Role(
            self, "SFNRole",
            assumed_by=iam.ServicePrincipal("states.amazonaws.com"),
        )
        source_fn.grant_invoke(sfn_role)
        recruiter_topic.grant_publish(sfn_role)
        sfn_role.add_to_policy(iam.PolicyStatement(
            actions=["bedrock:InvokeModel"],
            resources=["*"],
        ))

        state_machine = sfn.CfnStateMachine(
            self, "SourcingStateMachine",
            state_machine_name = "candidate-sourcing-pipeline",
            definition_string  = sm_def,
            role_arn           = sfn_role.role_arn,
        )

        fetch_jds_fn.add_environment("STATE_MACHINE_ARN", state_machine.ref)
        sfn_role_permission = iam.PolicyStatement(
            actions=["states:StartExecution"],
            resources=[state_machine.ref],
        )
        lambda_role.add_to_policy(sfn_role_permission)

        # ── EventBridge: schedule every 6 hrs ─────────────────────────────

        events.Rule(
            self, "SourcingSchedule",
            rule_name   = "candidate-sourcing-schedule",
            schedule    = events.Schedule.rate(Duration.hours(6)),
            targets     = [targets.LambdaFunction(fetch_jds_fn)],
        )

        # ── API Gateway ───────────────────────────────────────────────────

        api = apigw.RestApi(
            self, "SourcingAPI",
            rest_api_name         = "candidate-sourcing-api",
            description           = "Lenskart Candidate Sourcing Agent API",
            default_cors_preflight_options=apigw.CorsOptions(
                allow_origins=apigw.Cors.ALL_ORIGINS,
                allow_methods=apigw.Cors.ALL_METHODS,
            ),
        )

        batches = api.root.add_resource("batches")
        batches.add_method(
            "GET",
            apigw.LambdaIntegration(get_batch_fn),
        )

        # ── Outputs ───────────────────────────────────────────────────────

        cdk.CfnOutput(self, "APIUrl",           value=api.url)
        cdk.CfnOutput(self, "StateMachineArn",  value=state_machine.ref)
        cdk.CfnOutput(self, "QueueUrl",         value=queue.queue_url)
        cdk.CfnOutput(self, "RecruiterTopicArn",value=recruiter_topic.topic_arn)


app = cdk.App()
CandidateSourcingStack(
    app, "CandidateSourcingStack",
    env=cdk.Environment(region="ap-south-1"),
)
app.synth()
