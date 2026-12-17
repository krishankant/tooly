"""Traces for the lab, written to a file: one JSON line per span, appended, no collector needed.

The MCP SDK already makes spans for every message it sends and handles, and carries the
trace id from client to server inside each request's `_meta` (W3C `traceparent`). This
module only decides where finished spans go. Production would export to a collector
(OTLP) instead; the spans would be the same.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Sequence

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor, SpanExporter, SpanExportResult


class JsonLinesExporter(SpanExporter):
    def __init__(self, path: Path, service: str):
        self.path, self.service = Path(path), service

    def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
        with self.path.open("a") as f:      # append: earlier traces stay
            for span in spans:
                f.write(json.dumps({
                    "service": self.service, "name": span.name,
                    "trace_id": format(span.context.trace_id, "032x"),
                    "span_id": format(span.context.span_id, "016x"),
                    "parent_id": format(span.parent.span_id, "016x") if span.parent else None,
                    "start": span.start_time, "end": span.end_time,
                    "attributes": dict(span.attributes or {})}) + "\n")
        return SpanExportResult.SUCCESS


def setup_tracing(path: Path, service: str) -> None:
    """Send this process's spans to `path`. A process gets one tracer provider; later calls add a file."""
    provider = trace.get_tracer_provider()
    if not isinstance(provider, TracerProvider):
        provider = TracerProvider(resource=Resource.create({"service.name": service}))
        trace.set_tracer_provider(provider)
    provider.add_span_processor(SimpleSpanProcessor(JsonLinesExporter(path, service)))


def read_spans(path: Path) -> list[dict]:
    return [json.loads(line) for line in Path(path).read_text().splitlines() if line.strip()]
