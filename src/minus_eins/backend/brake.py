"""Cost brake: sets the reserved concurrency of the analysis Lambda to 0.

Triggered through SNS by the budget and by a CloudWatch alarm on Bedrock tokens. The message
itself is not read: only AWS Budgets and CloudWatch may publish to the topic (topic policy), so
any message means "stop". Releasing the brake is a deliberate step by a person:
`aws lambda delete-function-concurrency`.
"""

from typing import Any


def apply(client: Any, function_name: str) -> None:
    client.put_function_concurrency(FunctionName=function_name, ReservedConcurrentExecutions=0)
    print(f'{{"brake":"applied","function":"{function_name}"}}', flush=True)
