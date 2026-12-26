from prometheus_client import Counter, Histogram

HTTP_REQUESTS = Counter(
    "researchgraph_http_requests_total",
    "Completed HTTP requests.",
    ("method", "route", "status"),
)
HTTP_REQUEST_DURATION = Histogram(
    "researchgraph_http_request_duration_seconds",
    "HTTP request processing time.",
    ("method", "route"),
)
