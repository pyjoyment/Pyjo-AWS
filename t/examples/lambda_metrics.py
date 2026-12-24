import Pyjo.File
import Pyjo.JSON
import Pyjo.UserAgent

from Pyjo.Test import *

import os
import subprocess
import sys


# The event function of examples/lambda_metrics on AWS, at the Function URL of TEST_LAMBDA_METRICS_URL, or otherwise its
# handler in a process of its own, whose output is the log of the function

ROOT = Pyjo.File.curfile().dirname().dirname().dirname()
URL = (os.environ.get('TEST_LAMBDA_METRICS_URL') or '').rstrip('/')
REQUESTS = [
    ('GET', '/', None),
    ('POST', '/orders', {'amount': 10}),
    ('POST', '/orders', {'amount': 0}),
    ('GET', '/slow', None),
]

# The handler of the script, and its responses in the standard error
SCRIPT = """\
import json, sys
requests = json.loads(sys.argv.pop())
import app
for method, path, body in requests:
    event = {'version': '2.0', 'rawPath': path, 'requestContext': {'http': {'method': method}}, 'headers': {}}
    if body is not None:
        event['body'] = json.dumps(body)
    print(json.dumps(app.handler(event, None)), file=sys.stderr)
"""

if URL:
    ua = Pyjo.UserAgent.new(request_timeout=30)
    responses = []
    for method, path, body in REQUESTS:
        res = ua.start(ua.build_tx(method, f'{URL}{path}', json=body) if body else ua.build_tx(method, URL + path)).res
        responses.append((res.code, res.text))
    lines = None
else:
    env = {
        **os.environ,
        'AWS_LAMBDA_FUNCTION_NAME': 'shop',
        # Which start of the application detects, and which nothing requests
        'AWS_LAMBDA_RUNTIME_API': '127.0.0.1:9001',
        'PYJO_LAMBDA_INVOKE_MODE': 'BUFFERED',
        'PYTHONPATH': os.pathsep.join([ROOT.to_str(), *filter(None, [os.environ.get('PYTHONPATH')])]),
    }
    result = subprocess.run(
        [sys.executable, '-c', SCRIPT, Pyjo.JSON.to_json(REQUESTS)],
        capture_output=True,
        cwd=ROOT.child('examples', 'lambda_metrics', 'function').to_str(),
        env=env,
        text=True,
        timeout=30,
    )
    if result.returncode:
        diag(result.stderr)
    responses = [Pyjo.JSON.from_json(line) for line in result.stderr.splitlines() if line.startswith('{')]
    responses = [(res['statusCode'], res['body']) for res in responses]
    lines = [Pyjo.JSON.from_json(line) for line in result.stdout.splitlines()]

with subtest('Responses'):
    is_deeply_ok([code for code, _ in responses], [200, 201, 201, 200], 'statuses')
    like_ok(responses[0][1], r'^Hello Pyjoyment', 'hello')
    is_deeply_ok([Pyjo.JSON.from_json(body)['paid'] for _, body in responses[1:3]], [True, False], 'orders')
    is_ok(responses[3][1], 'slow body\n', 'chunks')

with subtest('Metrics'):
    if lines is None:
        skip('the metrics are in CloudWatch', 1)
    else:
        orders = [(line['status'], line['shop.orders']) for line in lines if 'shop.orders' in line]
        is_deeply_ok(orders, [('paid', 1), ('declined', 1)], 'orders')
        durations = [line for line in lines if 'http.server.request.duration' in line]
        is_deeply_ok([line['http.route'] for line in durations], ['/', '/orders', '/orders', '/slow'], 'routes')
        cmp_ok(durations[3]['http.server.request.duration'], '>=', 0.3, 'duration')
        namespaces = {line['_aws']['CloudWatchMetrics'][0]['Namespace'] for line in lines}
        is_deeply_ok(namespaces, {'Shop'}, 'namespace')

done_testing()
