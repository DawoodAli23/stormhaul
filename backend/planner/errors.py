"""Errors the API turns into a clear message for the driver."""


class PlannerError(Exception):
    """A problem worth showing to the user, with the HTTP status to use."""

    status_code = 400


class UpstreamError(PlannerError):
    """A third-party service failed or refused the request."""

    status_code = 502
