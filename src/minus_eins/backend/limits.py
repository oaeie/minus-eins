"""Every time and size limit of the backend in one place, so their order can be tested.

Order of the waits: one Bedrock call < analysis Lambda < the app's wait. The API Lambda answers
far below the 29 s after which API Gateway ends a request. The CDK stack reads these values too.
"""

from datetime import timedelta

API_GATEWAY_LIMIT_S = 29  # fixed by API Gateway
API_LAMBDA_TIMEOUT_S = 10
APP_WAIT_S = 90  # `timeoutMs` in app/src/api/client.ts
ANALYSIS_LAMBDA_TIMEOUT_S = 75

# One Bedrock call: connect plus read, at most twice (botocore "standard" retries).
BEDROCK_CONNECT_TIMEOUT_S = 3
BEDROCK_READ_TIMEOUT_S = 25
BEDROCK_MAX_ATTEMPTS = 2

# The app sends at most 1280 px JPEG, usually well below 1 MB.
PHOTO_MAX_BYTES = 3_000_000
UPLOAD_URL_EXPIRES_S = 300
# A request body is an id or a short description: anything larger is no request of the app.
REQUEST_MAX_BYTES = 4_096

# Jobs vanish from DynamoDB by TTL; S3 deletes leftover photos by lifecycle after one day.
# Both run late (TTL within days, lifecycle within 1–2 days), so the app promises 1–2 days.
JOB_TTL = timedelta(days=1)
PHOTO_EXPIRATION_DAYS = 1

# How long the app waits before asking again, while the analysis runs.
RETRY_AFTER_MS = 1500
