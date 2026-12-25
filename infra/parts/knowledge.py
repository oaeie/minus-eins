"""Stage 2 and 3: the knowledge base with the rules (S3 Vectors) and the guardrail.

Both are L1 (Cfn…) constructs: aws-cdk-lib has no stable L2 for them, and the alpha package
knows no S3 Vectors.
"""

import hashlib
import json

import aws_cdk as cdk
from aws_cdk import aws_bedrock as bedrock
from aws_cdk import aws_iam as iam
from aws_cdk import aws_s3 as s3
from aws_cdk import aws_s3vectors as s3vectors
from constructs import Construct

from parts.common import allow, service_role

EMBEDDING_MODEL = "amazon.titan-embed-text-v2:0"
EMBEDDING_DIMENSIONS = 1024

KB = bedrock.CfnKnowledgeBase
SOURCE = bedrock.CfnDataSource
GUARDRAIL = bedrock.CfnGuardrail


class KnowledgeBase(Construct):
    def __init__(self, scope: Construct, id: str, *, documents: s3.Bucket) -> None:
        super().__init__(scope, id)
        region, account = cdk.Aws.REGION, cdk.Aws.ACCOUNT_ID
        vectors = s3vectors.CfnVectorBucket(self, "vectors")
        index = s3vectors.CfnIndex(
            self,
            "index",
            vector_bucket_arn=vectors.attr_vector_bucket_arn,
            data_type="float32",
            dimension=EMBEDDING_DIMENSIONS,
            distance_metric="cosine",
            # Cannot be changed later: the chunk text is not filterable, so it does not count
            # against the small filterable metadata limit.
            metadata_configuration=s3vectors.CfnIndex.MetadataConfigurationProperty(
                non_filterable_metadata_keys=["AMAZON_BEDROCK_TEXT"]
            ),
        )
        embedding_arn = f"arn:aws:bedrock:{region}::foundation-model/{EMBEDDING_MODEL}"
        role = service_role(
            self,
            "role",
            "bedrock.amazonaws.com",
            f"arn:aws:bedrock:{region}:{account}:knowledge-base/*",
        )
        own_account = {"StringEquals": {"aws:ResourceAccount": account}}
        access = iam.Policy(
            role,
            "access",
            statements=[
                allow(["bedrock:InvokeModel"], [embedding_arn]),
                # Only our own bucket, even if a bucket of that name changes hands.
                allow(["s3:ListBucket"], [documents.bucket_arn], **own_account),
                allow(["s3:GetObject"], [documents.arn_for_objects("*")], **own_account),
                allow(
                    [
                        "s3vectors:PutVectors",
                        "s3vectors:GetVectors",
                        "s3vectors:DeleteVectors",
                        "s3vectors:QueryVectors",
                        "s3vectors:GetIndex",
                    ],
                    [index.attr_index_arn],
                ),
            ],
        )
        role.attach_inline_policy(access)
        self.knowledge_base = KB(
            self,
            "rules",
            name="minus-eins-rules",
            role_arn=role.role_arn,
            knowledge_base_configuration=KB.KnowledgeBaseConfigurationProperty(
                type="VECTOR",
                vector_knowledge_base_configuration=KB.VectorKnowledgeBaseConfigurationProperty(
                    embedding_model_arn=embedding_arn,
                    embedding_model_configuration=KB.EmbeddingModelConfigurationProperty(
                        bedrock_embedding_model_configuration=KB.BedrockEmbeddingModelConfigurationProperty(
                            dimensions=EMBEDDING_DIMENSIONS, embedding_data_type="FLOAT32"
                        )
                    ),
                ),
            ),
            storage_configuration=KB.StorageConfigurationProperty(
                type="S3_VECTORS",
                s3_vectors_configuration=KB.S3VectorsConfigurationProperty(
                    index_arn=index.attr_index_arn
                ),
            ),
        )
        self.data_source = SOURCE(
            self,
            "waste-guide",
            name="waste-guide",
            knowledge_base_id=self.knowledge_base.attr_knowledge_base_id,
            data_source_configuration=SOURCE.DataSourceConfigurationProperty(
                type="S3",
                s3_configuration=SOURCE.S3DataSourceConfigurationProperty(
                    bucket_arn=documents.bucket_arn
                ),
            ),
            # One document per entry already: splitting would only separate type from route.
            vector_ingestion_configuration=SOURCE.VectorIngestionConfigurationProperty(
                chunking_configuration=SOURCE.ChunkingConfigurationProperty(
                    chunking_strategy="NONE"
                )
            ),
            # On delete, keep the vectors: the index goes with the stack anyway, and deleting
            # them needs rights that may be gone by then.
            data_deletion_policy="RETAIN",
        )
        # Bedrock checks the role on creation, and the data source needs it until deleted:
        # create after the rights (role and inline policy), delete before them.
        for resource in (self.knowledge_base, self.data_source):
            resource.node.add_dependency(role)


class Guardrail(Construct):
    """Screens search hits. The analysis gets a fixed version, never DRAFT."""

    def __init__(self, scope: Construct, id: str) -> None:
        super().__init__(scope, id)
        filters = [
            # A prompt attack only exists in input; the output strength must be NONE.
            GUARDRAIL.ContentFilterConfigProperty(
                type="PROMPT_ATTACK", input_strength="HIGH", output_strength="NONE"
            ),
            *[
                GUARDRAIL.ContentFilterConfigProperty(
                    type=kind, input_strength="MEDIUM", output_strength="MEDIUM"
                )
                for kind in ("HATE", "INSULTS", "SEXUAL", "VIOLENCE", "MISCONDUCT")
            ],
        ]
        blocked_input = "Diese Eingabe kann ich nicht verarbeiten."
        blocked_output = "Dazu kann ich nichts vorschlagen."
        self.guardrail = GUARDRAIL(
            self,
            "guardrail",
            name="minus-eins",
            blocked_input_messaging=blocked_input,
            blocked_outputs_messaging=blocked_output,
            content_policy_config=GUARDRAIL.ContentPolicyConfigProperty(filters_config=filters),
        )
        # A version is a snapshot, and CloudFormation only replaces it when its properties
        # change. The hash of the configuration in the description makes every change of the
        # filters or texts publish a new version; the analysis then switches to it.
        config = {
            "filters": [(f.type, f.input_strength, f.output_strength) for f in filters],
            "messages": (blocked_input, blocked_output),
        }
        digest = hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()[:12]
        self.version = bedrock.CfnGuardrailVersion(
            self,
            "version",
            guardrail_identifier=self.guardrail.attr_guardrail_id,
            description=f"config {digest}",
        )
