# /// script
# requires-python = ">=3.12"
# dependencies = ["Pyjo-AWS", "Pyjo-OpenTelemetry"]
#
# [tool.uv.sources]
# Pyjo-AWS = { url = "https://github.com/pyjoyment/Pyjo-AWS/archive/refs/heads/main.tar.gz" }
# Pyjo-OpenTelemetry = { url = "https://github.com/pyjoyment/Pyjo-OpenTelemetry/archive/refs/heads/main.tar.gz" }
# ///
import Pyjo.AWS.Client
import Pyjo.AWS.Resource
import Pyjo.Metrics
import Pyjo.Metrics.Runtime
import Pyjo.UserAgent

from Pyjoyment.Lite import *

import os


plugin('Health')

# The metrics of the application and of Pyjoyment, sent to CloudWatch of OTEL_EXPORTER_OTLP_ENDPOINT, which takes 1000
# data points in a request. The requests of the credentials have metrics of their own, which nobody reads
if os.environ.get('OTEL_EXPORTER_OTLP_ENDPOINT'):
    aws = Pyjo.AWS.Client.new(service='monitoring', ua=Pyjo.UserAgent.new(metrics=Pyjo.Metrics.new()))
    plugin('OpenTelemetry', authorize=aws.authorize, max_data_points=1000)

    # The task, the cluster and the region, which are labels of the metrics
    @hook('after_server_start')
    async def after_server_start(server, app):
        attributes = await Pyjo.AWS.Resource.new().detect_p()
        app.metrics.resource = {**attributes, **app.metrics.resource}


# The metrics of the process and of Python
Pyjo.Metrics.Runtime.new(app.metrics)

# The metrics of the application, which ECS cannot know
orders = app.metrics.meter('shop').create_counter('shop.orders', unit='{order}', description='Orders.')


@get('/')
def index(c):
    c.render(text='Hello Pyjoyment on ECS, with metrics!')


@post('/orders')
def order(c):
    paid = (c.req.json('/amount') or 0) > 0
    orders.add(1, {'status': 'paid' if paid else 'declined'})
    c.render(json={'paid': paid}, status=201)


app.start()
