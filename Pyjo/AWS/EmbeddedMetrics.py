"""
Pyjo.AWS.EmbeddedMetrics - Metrics in the log, in the Embedded Metric Format
============================================================================
::

    import Pyjo.AWS.EmbeddedMetrics
    import Pyjo.Metrics

    metrics = Pyjo.Metrics.new()
    reader = Pyjo.AWS.EmbeddedMetrics.new(namespace='Shop', dimensions=['status'])
    metrics.add_reader(reader)

    metrics.meter('shop').create_counter('shop.orders', unit='{order}').add(1, {'status': 'paid'})

    # {"status":"paid","shop.orders":1,"_aws":{"Timestamp":1574109732004,"CloudWatchMetrics":[...]}}
    reader.write()

:mod:`Pyjo.AWS.EmbeddedMetrics` is a reader of :mod:`Pyjo.Metrics` that writes
the metrics as lines of JSON in the `Embedded Metric Format
<https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/CloudWatch_Embedded_Metric_Format_Specification.html>`_,
of which Amazon CloudWatch makes metrics when they come to CloudWatch Logs, as
the standard output of a function of AWS Lambda does. It makes no request and
needs no permission besides the one of the log. The plugin
:mod:`Pyjoyment.Plugin.CloudWatch` writes them at the end of each invocation.

The values
----------

CloudWatch adds up what it gets, and the metrics of :mod:`Pyjo.Metrics` are
those since the start, so each writing has what has changed since the one
before:

* A counter is its difference, and is left out without one. Its statistic is
  ``Sum``.
* A histogram is the values recorded in between. One value is exact. Of several,
  the histogram has only the buckets, so they are estimates in their buckets,
  whose number and sum are exact, and so are ``SampleCount``, ``Sum`` and
  ``Average``, while the percentiles are as good as the buckets.
* An up-down counter and a gauge are their value, of this process. Of the
  statistics, ``Maximum``, ``Minimum`` and ``Average`` make sense, and ``Sum``
  does not.

The names are those of OpenTelemetry, and the units those of CloudWatch: ``s`` is
``Seconds``, ``By`` is ``Bytes``, and ``{order}`` is ``Count``.

The dimensions
--------------

CloudWatch charges for each combination of the values of the dimensions of a
metric as for a metric of its own, so only the attributes of
:attr:`~Pyjo.AWS.EmbeddedMetrics.Pyjo_AWS_EmbeddedMetrics.dimensions` are
dimensions. The others are fields of the line, which CloudWatch Logs Insights
reads: ::

    fields `http.server.request.duration`, `http.request.method`
    | filter `http.route` = "/orders"

The value of a dimension is printable ASCII, so the other characters of an
attribute are percent-encoded.

See also
--------

:mod:`Pyjoyment.Plugin.CloudWatch`, :mod:`Pyjo.Metrics`,
:mod:`Pyjo.Metrics.Export`, https://pyjoyment.dev.

Classes
-------
"""

import Pyjo.Collection
import Pyjo.Metrics.Export

from Pyjo.Metrics.Export import Histogram, HistogramDataPoint, Sum
from Pyjo.Util import url_escape

import json
import math
import os
import sys
import time

from collections.abc import Iterable
from typing import Any, Self, TextIO


type Number = int | float

DIMENSIONS = ('http.route', 'http.response.status_code')
"""The attributes that are dimensions by default."""

EXCLUDE = ('http.server.active_requests', 'pyjo.info', 'python.info')
"""
The metrics that are left out by default, as their value is always the same: no
request is active when one has finished, and the ones of the versions are ``1``.
"""

# The limits of the format
_MAX_DIMENSIONS = 30
_MAX_METRICS = 100
_MAX_VALUES = 100
_MAX_LENGTH = 1024

# The units of UCUM, which OpenTelemetry has, and those of CloudWatch
_UNITS = {
    's': 'Seconds',
    'ms': 'Milliseconds',
    'us': 'Microseconds',
    'By': 'Bytes',
    'kBy': 'Kilobytes',
    'MBy': 'Megabytes',
    'GBy': 'Gigabytes',
    'bit': 'Bits',
    'By/s': 'Bytes/Second',
    'bit/s': 'Bits/Second',
    '%': 'Percent',
}


class Pyjo_AWS_EmbeddedMetrics(Pyjo.Metrics.Export.MetricReader):
    """
    :mod:`Pyjo.AWS.EmbeddedMetrics` inherits all attributes and methods from
    :class:`Pyjo.Metrics.Export.MetricReader` and implements the following new
    ones.
    """

    def __init__(
        self,
        *,
        dimensions: Iterable[str] = DIMENSIONS,
        exclude: Iterable[str] = EXCLUDE,
        handle: TextIO | None = None,
        namespace: str | None = None,
    ) -> None:
        """::

            reader = Pyjo.AWS.EmbeddedMetrics.new(namespace='Shop')

        Construct a new :mod:`Pyjo.AWS.EmbeddedMetrics` object.
        """
        super().__init__()

        self.dimensions = tuple(dimensions)
        """::

            names = reader.dimensions
            reader.dimensions = ('http.route', 'service.name')

        The names of the attributes that are dimensions of the metrics that have
        them, or that the resource has, as ``service.name``, :data:`DIMENSIONS` by
        default, and 30 at most.
        """
        if len(self.dimensions) > _MAX_DIMENSIONS:
            raise ValueError(f'CloudWatch takes {_MAX_DIMENSIONS} dimensions at most')

        self.exclude = frozenset(exclude)
        """::

            names = reader.exclude

        The names of the metrics that are left out, :data:`EXCLUDE` by default.
        """

        self.handle = handle
        """::

            handle = reader.handle
            reader.handle = sys.stderr

        The file that :meth:`write` writes to, the standard output of the moment
        by default.
        """

        self.namespace = (
            namespace
            or os.environ.get('AWS_EMF_NAMESPACE')
            or os.environ.get('AWS_LAMBDA_FUNCTION_NAME')
            or 'Pyjoyment'
        )
        """::

            namespace = reader.namespace

        The namespace of the metrics in CloudWatch, defaults to the value of the
        ``AWS_EMF_NAMESPACE`` environment variable, the name of the function of
        AWS Lambda or ``Pyjoyment``.
        """

        # The last count, sum and buckets of each counter and histogram, whose difference is written
        self._last: dict[tuple[str, ...], tuple[Number, ...]] = {}

    def lines(self) -> Pyjo.Collection.object[str]:
        """::

            collection = reader.lines()

        Collect the metrics and return what has changed since the call before as
        lines of JSON, one for each combination of attributes.
        """
        now = time.time_ns() // 1_000_000
        lines: Pyjo.Collection.object[str] = Pyjo.Collection.new()
        for resource in self.collect().resource_metrics:
            # The metrics of the same attributes, which share a line, unless it has the metric already or is full
            groups: dict[str, tuple[dict[str, Any], list[dict[str, tuple[str, Any]]]]] = {}
            for scope in resource.scope_metrics:
                for metric in scope.metrics:
                    if metric.name in self.exclude:
                        continue
                    for point in metric.data.data_points:
                        key = _dumps(point.attributes, sort_keys=True)
                        for value in self._values((scope.scope.name, metric.name, key), metric.data, point):
                            documents = groups.setdefault(key, (point.attributes, []))[1]
                            for document in documents:
                                if metric.name not in document and len(document) < _MAX_METRICS:
                                    break
                            else:
                                documents.append(document := {})
                            document[metric.name] = (metric.unit, value)
            for attributes, documents in groups.values():
                for document in documents:
                    lines.append(self._line(now, resource.resource.attributes, attributes, document))
        return lines

    def write(self) -> Self:
        """::

            reader = reader.write()

        Write the :meth:`lines` to :attr:`handle`, and nothing when nothing has
        changed.
        """
        if lines := self.lines():
            handle = self.handle or sys.stdout
            # At once, so that the lines of another thread do not come into them
            handle.write(''.join(f'{line}\n' for line in lines))
            handle.flush()
        return self

    # The numbers of a data point to write, or lists of them
    def _values(self, key: tuple[str, ...], data: Any, point: Any) -> list[Any]:
        if isinstance(data, Histogram):
            return self._histogram(key, point)
        if not math.isfinite(point.value):
            return []
        if not (isinstance(data, Sum) and data.is_monotonic):
            return [point.value]
        (value,) = self._difference(key, (point.value,))
        return [value] if value else []

    def _histogram(self, key: tuple[str, ...], point: HistogramDataPoint) -> list[Any]:
        if not math.isfinite(point.sum):
            return []
        total, *counts = self._difference(key, (point.sum, *point.bucket_counts))
        count = int(sum(counts))
        if count < 2:
            return [total] if count else []

        # The bounds of the bucket of each value, within the minimum and the maximum, which are those since the start
        edges = (point.min, *point.explicit_bounds, point.max)
        lows: list[Number] = []
        highs: list[Number] = []
        for i, n in enumerate(counts):
            lows += [max(edges[i], point.min)] * int(n)
            highs += [min(edges[i + 1], point.max)] * int(n)

        # The same place between the bounds for all, the one that gives their sum
        low, high = sum(lows), sum(highs)
        place = min(max((total - low) / (high - low), 0), 1) if high > low else 0
        values = [_round(a + place * (b - a)) for a, b in zip(lows, highs, strict=True)]
        return [values[i : i + _MAX_VALUES] for i in range(0, count, _MAX_VALUES)]

    # The difference since the last time, or the whole of what started again
    def _difference(self, key: tuple[str, ...], now: tuple[Number, ...]) -> tuple[Number, ...]:
        last = self._last.get(key)
        self._last[key] = now
        if (
            last is None
            or len(last) != len(now)
            or any(a < b for a, b in zip(now[1:] or now, last[1:] or last, strict=True))
        ):
            return now
        return tuple(_round(a - b) for a, b in zip(now, last, strict=True))

    def _line(
        self,
        now: int,
        resource: dict[str, Any],
        attributes: dict[str, Any],
        document: dict[str, tuple[str, Any]],
    ) -> str:
        root = dict(attributes)
        dimensions: list[str] = []
        for name in self.dimensions:
            value = attributes.get(name, resource.get(name))
            if name not in document and value is not None and (text := _dimension(value)):
                root[name] = text
                dimensions.append(name)
        metrics: list[dict[str, str]] = []
        for name, (unit, value) in document.items():
            root[name] = value
            metrics.append({'Name': name, 'Unit': 'Count' if unit.startswith('{') else _UNITS.get(unit, 'None')})
        root['_aws'] = {
            'Timestamp': now,
            'CloudWatchMetrics': [{'Namespace': self.namespace, 'Dimensions': [dimensions], 'Metrics': metrics}],
        }
        return _dumps(root)


# The value of a dimension, a string of printable ASCII that is not blank
def _dimension(value: Any) -> str:
    text = value if isinstance(value, str) else _dumps(value)
    return url_escape(text.encode(), rb'\x00-\x1f\x7f-\xff').decode('ascii')[:_MAX_LENGTH].strip()


# ASCII, as the encoding of the standard output is the one of the environment
def _dumps(value: Any, *, sort_keys: bool = False) -> str:
    return json.dumps(value, default=str, separators=(',', ':'), sort_keys=sort_keys)


# A difference of floats without the digits of its error
def _round(value: Number) -> Number:
    return float(f'{value:.12g}') if isinstance(value, float) else value


new = Pyjo_AWS_EmbeddedMetrics.new
object = Pyjo_AWS_EmbeddedMetrics
EmbeddedMetrics = Pyjo_AWS_EmbeddedMetrics
