import Pyjo.File
import Pyjo.IOLoop
import Pyjo.JSON
import Pyjo.Metrics
import Pyjo.Server.Daemon
import Pyjoyment

from Pyjo.Test import *

import os
import subprocess
import sys


# The plugin in an event function, which the runtime client of Pyjo.Server.Lambda runs in a process of its own, as a
# custom runtime does, against a Runtime API of the test. Its output is the log of the function

ROOT = Pyjo.File.curfile().dirname().dirname().to_str()
TMP = Pyjo.File.tempdir()
TMP.child('app.py').spew(b"""\
import Pyjo.Promise

from Pyjoyment.Lite import *

app.log.level = 'fatal'
plugin('CloudWatch', namespace='Shop', dimensions=['http.route', 'http.response.status_code', 'status'])
orders = app.metrics.meter('shop').create_counter('shop.orders', unit='{order}')


@post('/orders/:id')
async def order(c):
    orders.add(1, {'status': 'paid'})
    await Pyjo.Promise.timer(0.05)
    c.render(json={'paid': True}, status=201)


@get('/count')
async def count(c):
    for n in range(3):
        c.write_chunk(f'{n}\\n'.encode())
        await Pyjo.Promise.timer(0.05)
    orders.add(3, {'status': 'streamed'})
    c.finish()


handler = app.start()
""")


def event(method, path):
    return {'version': '2.0', 'rawPath': path, 'requestContext': {'http': {'method': method}}, 'headers': {}}


# The lines that the log has when the runtime client asks for each invocation, before which Lambda freezes the
# environment
def invoke(events, mode):
    api = Pyjoyment.new()
    api.log.level = 'fatal'
    log = TMP.child(f'{mode}.log')
    lines, posts, queue = [], [], list(events)

    @api.routes.get('/2018-06-01/runtime/invocation/next')
    def next_(c):
        lines.append(log.slurp().decode().splitlines())
        if not queue:
            Pyjo.IOLoop.stop()
            return c.render_later()
        c.res.headers.header('Lambda-Runtime-Aws-Request-Id', str(len(queue)))
        c.render(json=queue.pop(0))

    def response(c):
        posts.append(c.req.body)
        c.render(data=b'', status=202)

    api.routes.post('/2018-06-01/runtime/invocation/<id>/response').to(cb=response)
    daemon = Pyjo.Server.Daemon.new(app=api, listen=['http://127.0.0.1'], silent=True).start()
    env = {
        **os.environ,
        'AWS_LAMBDA_FUNCTION_NAME': 'shop',
        'AWS_LAMBDA_RUNTIME_API': f'127.0.0.1:{daemon.ports()[0]}',
        'PYJO_LAMBDA_INVOKE_MODE': mode,
        'PYTHONPATH': os.pathsep.join([ROOT, *filter(None, [os.environ.get('PYTHONPATH')])]),
    }
    with open(log.to_str(), 'wb') as f:
        process = subprocess.Popen(
            [sys.executable, '-m', 'Pyjo.Server.Lambda', 'app.handler'], cwd=TMP.to_str(), env=env, stdout=f
        )
        timer = Pyjo.IOLoop.timer(30, lambda loop: loop.stop())
        try:
            Pyjo.IOLoop.start()
        finally:
            Pyjo.IOLoop.remove(timer)
            process.terminate()
            process.wait(10)
            daemon.close()
    return [[Pyjo.JSON.from_json(line) for line in part] for part in lines], posts


# The metrics of the lines with the values of their dimensions
def metrics(documents):
    got = {}
    for document in documents:
        (directive,) = document['_aws']['CloudWatchMetrics']
        dimensions = tuple(document[name] for name in directive['Dimensions'][0])
        for metric in directive['Metrics']:
            got[(directive['Namespace'], metric['Name'], *dimensions)] = document[metric['Name']]
    return got


for mode in ('BUFFERED', 'RESPONSE_STREAM'):
    with subtest(mode):
        paths = (('POST', '/orders/1'), ('POST', '/orders/2'), ('GET', '/count'), ('GET', '/missing'))
        lines, posts = invoke([event(*path) for path in paths], mode)
        is_ok(len(posts), 4, 'responses')
        is_deeply_ok(lines[0], [], 'nothing before the first invocation')
        parts = [metrics(now[len(last) :]) for last, now in zip(lines, lines[1:], strict=False)]
        duration = ('Shop', 'http.server.request.duration')
        is_deeply_ok(
            [sorted(part) for part in parts],
            [
                [(*duration, '/orders/:id', '201'), ('Shop', 'shop.orders', 'paid')],
                [(*duration, '/orders/:id', '201'), ('Shop', 'shop.orders', 'paid')],
                [(*duration, '/count', '200'), ('Shop', 'shop.orders', 'streamed')],
                [(*duration, '404')],
            ],
            'metrics of each invocation at its end',
        )
        is_deeply_ok([part.get(('Shop', 'shop.orders', 'paid')) for part in parts[:2]], [1, 1], 'differences')
        ok(0.05 <= parts[1][(*duration, '/orders/:id', '201')] < 5, 'duration of one request')
        cmp_ok(parts[2][(*duration, '/count', '200')], '>=', 0.15, 'duration of the whole body')

with subtest('Outside of AWS Lambda'):
    os.environ.pop('AWS_LAMBDA_FUNCTION_NAME', None)
    app = Pyjoyment.new()
    app.metrics = Pyjo.Metrics.new()
    is_ok(app.plugin('CloudWatch'), None, 'no reader')
    ok(not app.metrics.recording, 'nothing records')

    os.environ['AWS_LAMBDA_FUNCTION_NAME'] = 'shop'
    other = Pyjo.Metrics.new()
    reader = app.plugin('CloudWatch', metrics=other)
    is_ok(reader.namespace, 'shop', 'name of the function')
    ok(other.recording and not app.metrics.recording, 'other metrics')

done_testing()
