"""Everything that is measured while the desk runs: Prometheus numbers, and one OpenTelemetry trace for each answer."""
import os
from functools import lru_cache

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from prometheus_client import Counter, Gauge, Histogram

BUCKETS = (.005, .01, .025, .05, .1, .25, .5, 1, 1.5, 2, 3, 5, 8, 13, 20)
ANSWERS = Counter("desk_answers", "Answers given", ["route"])
SECONDS = Histogram("desk_answer_seconds", "Time from message to answer", ["route"], buckets=BUCKETS)
GPU = Counter("desk_gpu_seconds", "Seconds of work on the graphics card", ["model"])
TOKENS = Counter("desk_tokens", "Tokens read and written by the models", ["model", "kind"])
CACHE = Counter("desk_cache", "Cache lookups", ["result"])
GUARD = Counter("desk_guard", "Messages and answers stopped by a check", ["where"])
MODEL_ERRORS = Counter("desk_model_errors", "Calls to a model that failed", ["model"])
STALE = Counter("desk_cache_dropped", "Cached answers dropped because a policy changed")
IN_FLIGHT = Gauge("desk_in_flight", "Messages being answered right now, from the moment they come in")
TURNED_AWAY = Counter("desk_turned_away", "Messages refused because too many were already waiting")
AT_MODEL = Gauge("desk_at_model", "Messages waiting for a model or being answered by one")
WAITING = Gauge("desk_model_waiting", "Messages waiting for a free place at a model", ["model"])
CHECKS = Counter("desk_check_questions", "Questions with a known answer, asked all the time to watch quality", ["result"])
VERSION = Gauge("desk_release", "Which release is running", ["version"])

for route in ("ready", "cache", "small", "big", "person"):
    ANSWERS.labels(route), SECONDS.labels(route)
for r in ("right", "wrong"):
    CHECKS.labels(r)


@lru_cache  # one for the whole program
def tracing():
    """Traces go to a collector only when one is configured (the Kubernetes setup). Otherwise they cost almost nothing."""
    provider = TracerProvider(resource=Resource.create({"service.name": "support-desk", "service.version": os.environ.get("DESK_VERSION", "local")}))
    if os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT"):
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
    trace.set_tracer_provider(provider)
    return trace.get_tracer("desk")
