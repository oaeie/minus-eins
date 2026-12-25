"""AWS error codes that concern a busy moment, not the request: trying again later may work."""

BUSY_ERRORS = frozenset(
    {
        "ThrottlingException",
        "ModelTimeoutException",
        "ModelErrorException",
        "ServiceUnavailableException",
        "InternalServerException",
    }
)
