import Pyjo.File
import Pyjo.IOLoop.Server
import Pyjo.UserAgent

from Pyjo.Test import *

import os
import re
import subprocess
import sys
import time


# The service of examples/ecs_metrics on ECS, at the URL of TEST_ECS_METRICS_URL, or otherwise the example in a process
# of its own, with the environment of a task of Fargate, against the metadata and the credentials of the task and
# CloudWatch of the test, in another one

tmp = Pyjo.File.tempdir()
ROOT = Pyjo.File.curfile().dirname().dirname().dirname()
EXAMPLE = ROOT.child('examples', 'ecs_metrics', 'app', 'app.py').to_str()
URL = (os.environ.get('TEST_ECS_METRICS_URL') or '').rstrip('/')

AWS = tmp.child('aws.py').spew("""\
from Pyjoyment.Lite import *

app.log.level = 'fatal'
exports = []
ARN = 'arn:aws:ecs:eu-central-1:123456789012'


@get('/')
def index(c):
    c.render(text='AWS')


@get('/v4/1')
def container(c):
    c.render(json={'Name': 'app', 'DockerId': '1-2', 'ContainerARN': f'{ARN}:container/shop/1/2'})


@get('/v4/1/task')
def task(c):
    c.render(json={'Cluster': 'shop', 'TaskARN': f'{ARN}:task/shop/1', 'Family': 'shop', 'Revision': '3'})


@get('/credentials')
def credentials(c):
    c.render(json={'AccessKeyId': 'AKIDTASK', 'SecretAccessKey': 'secret', 'Token': 'session'})


@post('/v1/metrics')
def export(c):
    headers = c.req.headers
    authorization, token = headers.authorization, headers.header('X-Amz-Security-Token')
    metrics = c.req.json()['resourceMetrics'][0]
    exports.append({'authorization': authorization, 'token': token, 'metrics': metrics})
    c.render(json={})


@get('/exports')
def exports_action(c):
    c.render(json=exports)


app.start()
""")

ua = Pyjo.UserAgent.new(max_connections=0)
servers = []


# Until the path answers with 200, as the one of the readiness does once the hooks of the start are done
def serve(script, path, **env):
    base = f'http://127.0.0.1:{Pyjo.IOLoop.Server.object.generate_port()}'
    env = {'PYTHONPATH': os.pathsep.join(path for path in sys.path if path), **env}
    process = subprocess.Popen([sys.executable, str(script), 'daemon', '-l', base], env={**ENV, **env})
    servers.append(process)
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline and process.poll() is None:
        if ua.get(f'{base}{path}').res.code == 200:
            break
        time.sleep(0.1)
    return base


# The environment without the credentials and the variables of OpenTelemetry of whoever runs the test
NAMES = re.compile(r'^(AWS_|ECS_|OTEL_|PYJO_LISTEN)')
ENV = {name: value for name, value in os.environ.items() if not NAMES.match(name)}

try:
    if URL:
        aws, base = None, URL
    else:
        aws = serve(AWS, '/')
        base = serve(
            EXAMPLE,
            '/readyz',
            AWS_CONFIG_FILE=str(tmp.child('config')),
            AWS_CONTAINER_CREDENTIALS_FULL_URI=f'{aws}/credentials',
            AWS_REGION='eu-central-1',
            AWS_SHARED_CREDENTIALS_FILE=str(tmp.child('credentials')),
            ECS_CONTAINER_METADATA_URI_V4=f'{aws}/v4/1',
            OTEL_EXPORTER_OTLP_ENDPOINT=aws,
            OTEL_METRIC_EXPORT_INTERVAL='500',
            OTEL_SERVICE_NAME='shop',
            PYJO_LOG_LEVEL='warn',
        )

    with subtest('Application'):
        like_ok(ua.get(f'{base}/').res.text, r'^Hello Pyjoyment', 'hello')
        is_ok(ua.get(f'{base}/readyz').res.code, 200, 'ready')
        # The path of the health check of the task, which ECS runs in the container
        probe = re.search(
            r'127\.0\.0\.1:8080(/[^\']*)', ROOT.child('examples', 'ecs_metrics', 'service.tf').slurp().decode()
        )
        is_ok(ua.get(f'{base}{probe[1] if probe else ""}').res.code, 200, 'health check of the task')
        for amount, paid in ((10, True), (0, False), (5, True)):
            tx = ua.post(f'{base}/orders', json={'amount': amount})
            is_deeply_ok((tx.res.code, tx.res.json()), (201, {'paid': paid}), f'order of {amount}')

    with subtest('Metrics'):
        if aws is None:
            skip('the metrics are in CloudWatch', 1)
        else:
            # The export after the last order
            found, counts = {}, {}
            deadline = time.monotonic() + 30
            while sum(counts.values()) < 3 and time.monotonic() < deadline:
                time.sleep(0.2)
                exports = ua.get(f'{aws}/exports').res.json()
                for export in exports:
                    for scope in export['metrics']['scopeMetrics']:
                        found.update({metric['name']: metric for metric in scope['metrics']})
                points = found['shop.orders']['sum']['dataPoints'] if 'shop.orders' in found else []
                counts = {point['attributes'][0]['value']['stringValue']: int(point['asInt']) for point in points}

            is_deeply_ok(counts, {'paid': 2, 'declined': 1}, 'orders')
            scope = r'^AWS4-HMAC-SHA256 Credential=AKIDTASK/\d{8}/eu-central-1/monitoring/aws4_request, '
            like_ok(exports[-1]['authorization'], scope, 'signature')
            is_deeply_ok({export['token'] for export in exports}, {'session'}, 'token of the session')
            attributes = exports[-1]['metrics']['resource']['attributes']
            resource = {item['key']: item['value'].get('stringValue') for item in attributes}
            expected = {
                'aws.ecs.cluster.arn': 'arn:aws:ecs:eu-central-1:123456789012:cluster/shop',
                'aws.ecs.task.revision': '3',
                'cloud.account.id': '123456789012',
                'cloud.platform': 'aws_ecs',
                'cloud.region': 'eu-central-1',
                'service.name': 'shop',
            }
            is_deeply_ok({name: resource.get(name) for name in expected}, expected, 'resource')
            ok('http.server.request.duration' in found, 'requests of the application')
            ok('process.uptime' in found, 'process')
            ok('http.client.request.duration' not in found, 'no requests of the exporter and of the credentials')
finally:
    for process in reversed(servers):
        process.terminate()
        process.wait()

done_testing()
