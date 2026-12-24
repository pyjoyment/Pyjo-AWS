"""
Pyjoyment.Plugin.CloudWatch - Amazon CloudWatch plugin
======================================================
::

    # Pyjoyment
    app.plugin('CloudWatch')
    app.plugin('CloudWatch', namespace='Shop')

    # Pyjoyment.Lite
    plugin('CloudWatch')
    plugin('CloudWatch', namespace='Shop', dimensions=['http.route', 'status'])

:mod:`Pyjoyment.Plugin.CloudWatch` gives the metrics of an application on AWS
Lambda and of Pyjoyment, ``app.metrics`` of :mod:`Pyjo.Metrics`, to Amazon
CloudWatch. It writes them at the end of each invocation to the standard output,
the log of the function, in the Embedded Metric Format, of which CloudWatch makes
metrics on its own, so it makes no request, which would make the invocation
longer, and needs no permission besides the one of the log. The values and the
dimensions are those of :mod:`Pyjo.AWS.EmbeddedMetrics`. ::

    plugin('CloudWatch', namespace='Shop', dimensions=['http.route', 'http.response.status_code', 'status'])

    orders = app.metrics.meter('shop').create_counter('shop.orders', unit='{order}')
    orders.add(1, {'status': 'paid'})

Outside of AWS Lambda, where ``AWS_LAMBDA_FUNCTION_NAME`` is not set, the plugin
does nothing, so the metrics cost nothing, and the output of ``daemon`` has no
lines of them. A server that runs all the time, as on Amazon ECS, sends its
metrics with ``Pyjoyment.Plugin.OpenTelemetry`` of the distribution
Pyjo-OpenTelemetry and :meth:`Pyjo.AWS.Client.Pyjo_AWS_Client.authorize`.

The metrics
-----------

Lambda has ``Duration``, ``Invocations`` and ``Errors`` of the whole function
itself. The application adds:

* its own metrics;
* ``http.server.request.duration``, by the route and the status;
* ``http.client.request.duration`` of :mod:`Pyjo.UserAgent`, which tells what the
  function waits for, by the status, and by the host with ``server.address`` in
  the dimensions;
* those of :mod:`Pyjo.Metrics.Runtime`, when the application adds them, each of
  which CloudWatch charges for. Those that make sense on Lambda are
  ``process.cpu.time`` and ``process.memory.usage``.

The metrics of the connections and of the workers of a server do not exist
there, as Lambda has no server of its own.

Options
-------

:mod:`Pyjoyment.Plugin.CloudWatch` supports the following options.

dimensions
~~~~~~~~~~
::

    # Pyjoyment.Lite
    plugin('CloudWatch', dimensions=['http.route', 'http.response.status_code', 'server.address'])

The attributes that are dimensions of the metrics, defaults to ``http.route`` and
``http.response.status_code``. CloudWatch charges for each combination of their
values as for a metric.

exclude
~~~~~~~
::

    # Pyjoyment.Lite
    plugin('CloudWatch', exclude=['http.server.active_requests', 'process.uptime'])

The names of the metrics that are left out, defaults to
:data:`Pyjo.AWS.EmbeddedMetrics.EXCLUDE`.

handle
~~~~~~
::

    # Pyjoyment.Lite
    plugin('CloudWatch', handle=sys.stderr)

The file that the lines are written to, defaults to the standard output.

metrics
~~~~~~~
::

    # Pyjoyment.Lite
    plugin('CloudWatch', metrics=Pyjo.Metrics.new())

The :mod:`Pyjo.Metrics` to write, defaults to ``app.metrics``.

namespace
~~~~~~~~~
::

    # Pyjoyment.Lite
    plugin('CloudWatch', namespace='Shop')

The namespace of the metrics, defaults to the value of the ``AWS_EMF_NAMESPACE``
environment variable or the name of the function.

See also
--------

:mod:`Pyjo.AWS.EmbeddedMetrics`, :mod:`Pyjo.Metrics`, :mod:`Pyjo.Server.Lambda`,
https://pyjoyment.dev.

Classes
-------
"""

import Pyjoyment.Plugin

import importlib
import os

from typing import TYPE_CHECKING, Any


if TYPE_CHECKING:
    import Pyjoyment


# Pyright takes the regular package Pyjo of Pyjoyment, which hides the modules of the checkout
_embedded: Any = importlib.import_module('Pyjo.AWS.EmbeddedMetrics')


class Pyjoyment_Plugin_CloudWatch(Pyjoyment.Plugin.object):
    """
    :mod:`Pyjoyment.Plugin.CloudWatch` inherits all methods from
    :mod:`Pyjoyment.Plugin` and implements the following new ones.
    """

    # The reader is Any, as its module is
    def register(self, app: 'Pyjoyment.object', conf: dict[str, Any] | None = None) -> Any:
        """::

            reader = plugin.register(Pyjoyment.new())
            reader = plugin.register(Pyjoyment.new(), {'namespace': 'Shop'})

        Register the hook in :mod:`Pyjoyment` application and return its
        :mod:`Pyjo.AWS.EmbeddedMetrics`, or ``None`` outside of AWS Lambda.
        """
        if not os.environ.get('AWS_LAMBDA_FUNCTION_NAME'):
            return None
        conf = conf or {}
        options = ('dimensions', 'exclude', 'handle', 'namespace')
        reader = _embedded.new(**{name: conf[name] for name in options if name in conf})
        metrics: Any = given if (given := conf.get('metrics')) is not None else app.metrics
        metrics.add_reader(reader)

        # After the server, which has recorded the duration of the request in its own subscriber, and before the end of
        # the invocation, when Lambda freezes the process, as after_server_stop never comes there
        def finish(tx: Any) -> None:
            reader.write()

        def before_dispatch(c: Any) -> None:
            c.tx.on('finish', finish)

        app.hook('before_dispatch', before_dispatch)
        return reader


new = Pyjoyment_Plugin_CloudWatch.new
object = Pyjoyment_Plugin_CloudWatch
CloudWatch = Pyjoyment_Plugin_CloudWatch
