"""The single outbound HTTP path, and the checks every response goes through.

Two failure modes seen from real USGS and USFS services shape this module, and
neither announces itself as an error:

- A service returns HTTP 200 with an empty or truncated body. TNM did this for
  a bounding box that had returned 160 tiles twenty minutes earlier, three
  times in a row, with no error field. Read as data, that is "no tiles here".
- A service ignores a spatial filter and returns everything. MRDS did this,
  serving 697 MB for a bbox query.

So: transport failures retry and then raise, never returning a partial result
as though it were complete; and any adapter passing a bbox verifies the bbox
was honoured.
"""

import time

import requests


class SourceUnavailable(RuntimeError):
    """A source could not be reached, or returned something unusable."""


class SuspiciousResponse(RuntimeError):
    """A source answered, but the answer contradicts what was asked for."""


class MissingFieldError(ValueError):
    """A response arrived but lacked a field the adapter depends on.

    Distinct from `SourceUnavailable`: the service answered, so it is reachable.
    What is absent is a field the adapter cannot proceed without, and every
    adapter raises this one type for that situation so a caller can catch it
    without knowing which source it came from.
    """


# Retried status codes. 429 and 5xx are transient by definition; 403 and 404 are
# not, and retrying them just delays a real error report.
_RETRY_STATUS = frozenset({429, 500, 502, 503, 504})


def classify_status(status_code):
    """Return `"ok"`, `"retry"`, or `"fatal"` for an HTTP status code.

    Extracted as a pure function because it is the load-bearing decision in
    `_get`, and the only part of it testable without mocking the boundary. An
    earlier revision folded it into `_get` and called `raise_for_status()`
    inside the same `try` that catches `RequestException`; since `HTTPError`
    subclasses `RequestException`, every 404 was swallowed and retried through
    the full backoff before being reported. Keeping the decision separate makes
    that class of mistake visible.
    """
    if status_code in _RETRY_STATUS:
        return "retry"
    if 200 <= status_code < 400:
        return "ok"
    return "fatal"


def _get(url, params, timeout, attempts, what):
    last = None
    for attempt in range(attempts):
        try:
            response = requests.get(url, params=params, timeout=timeout)
        except requests.RequestException as exc:
            last = str(exc)
        else:
            verdict = classify_status(response.status_code)
            if verdict == "ok":
                return response
            if verdict == "fatal":
                raise SourceUnavailable(
                    f"{what}: HTTP {response.status_code} {response.reason}, not retryable"
                )
            last = f"HTTP {response.status_code} {response.reason}"
        if attempt < attempts - 1:
            # Exponential backoff. These are public services with no SLA and
            # observed rate limiting; hammering them turns a transient outage
            # into a persistent one.
            time.sleep(2**attempt)
    raise SourceUnavailable(f"{what}: {attempts} attempts failed, last was {last}")


def get_json(url, params, *, timeout=60.0, attempts=4, what=None):
    """GET and parse JSON, retrying transport failures then raising."""
    what = what or url
    response = _get(url, params, timeout, attempts, what)
    try:
        return response.json()
    except ValueError as exc:
        # A 200 whose body is not JSON is a service in trouble, not a data
        # answer. Raising keeps it from being mistaken for an empty result.
        raise SourceUnavailable(f"{what}: HTTP 200 but body is not JSON ({exc})") from exc


def get_text(url, params, *, timeout=60.0, attempts=4, what=None):
    """GET and return the body as text, retrying transport failures then raising."""
    what = what or url
    return _get(url, params, timeout, attempts, what).text


def assert_within_bbox(points, bbox, what):
    """Raise unless every point falls inside `bbox`.

    `bbox` is `(minx, miny, maxx, maxy)` in the same CRS as `points`, and the
    test is inclusive of the boundary. An empty sequence passes: whether an
    empty result is legitimate is the calling adapter's judgement, not this
    function's.
    """
    minx, miny, maxx, maxy = bbox
    # Materialised before iterating twice. A generator argument would be
    # exhausted by the comprehension below, leaving `total` at zero and the
    # error message reporting "3 of 0".
    points = list(points)
    outside = [(x, y) for x, y in points if not (minx <= x <= maxx and miny <= y <= maxy)]
    if outside:
        total = len(points)
        raise SuspiciousResponse(
            f"{what}: {len(outside)} of {total} returned points fall outside the requested "
            f"bbox {bbox}; the spatial filter was not honoured. First stray: {outside[0]}"
        )
