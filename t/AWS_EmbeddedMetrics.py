import Pyjo.AWS.EmbeddedMetrics
import Pyjo.JSON
import Pyjo.JSON.Schema
import Pyjo.Metrics

from Pyjo.Test import *

import io
import os


# The schema of the documentation of the format, without its titles and examples
PRINTABLE = r'^[ -~]*[!-~][ -~]*$'
SCHEMA = Pyjo.JSON.Schema.new(
    {
        'type': 'object',
        'required': ['_aws'],
        'properties': {
            '_aws': {
                'type': 'object',
                'required': ['Timestamp', 'CloudWatchMetrics'],
                'properties': {
                    'Timestamp': {'type': 'integer'},
                    'CloudWatchMetrics': {
                        'type': 'array',
                        'items': {
                            'type': 'object',
                            'required': ['Namespace', 'Dimensions', 'Metrics'],
                            'properties': {
                                'Namespace': {
                                    'type': 'string',
                                    'pattern': PRINTABLE,
                                    'minLength': 1,
                                    'maxLength': 255,
                                },
                                'Dimensions': {
                                    'type': 'array',
                                    'minItems': 1,
                                    'items': {
                                        'type': 'array',
                                        'maxItems': 30,
                                        'items': {
                                            'type': 'string',
                                            'pattern': '^(?:[!-9;-~]| +[!-~])[ -~]*$',
                                            'maxLength': 250,
                                        },
                                    },
                                },
                                'Metrics': {
                                    'type': 'array',
                                    'maxItems': 100,
                                    'items': {
                                        'type': 'object',
                                        'required': ['Name'],
                                        'properties': {
                                            'Name': {'type': 'string', 'pattern': PRINTABLE, 'maxLength': 255},
                                            'Unit': {'enum': ['Seconds', 'Milliseconds', 'Bytes', 'Count', 'None']},
                                        },
                                    },
                                },
                            },
                        },
                    },
                },
            }
        },
    }
)


# The documents of the lines, which are valid, and what a target of a reference has to be
def documents(reader):
    documents = reader.lines().map(Pyjo.JSON.from_json)
    problems = []
    for document in documents:
        problems += SCHEMA.validate(document).errors
        for directive in document['_aws']['CloudWatchMetrics']:
            problems += [n for n in directive['Dimensions'][0] if not isinstance(document[n], str) or not document[n]]
            for metric in directive['Metrics']:
                value = document[metric['Name']]
                numbers = value if isinstance(value, list) else [value]
                if len(numbers) > 100 or not all(type(n) in (int, float) for n in numbers):
                    problems.append(metric['Name'])
    if problems:
        diag(problems)
    return documents if not problems else None


# A line without the time, as its fields, its dimensions and its metrics with their units
def summary(document):
    (directive,) = document['_aws']['CloudWatchMetrics']
    fields = {name: value for name, value in document.items() if name != '_aws'}
    return fields, directive['Dimensions'], {metric['Name']: metric['Unit'] for metric in directive['Metrics']}


def setup(**kwargs):
    metrics = Pyjo.Metrics.new()
    reader = Pyjo.AWS.EmbeddedMetrics.new(**kwargs)
    metrics.add_reader(reader)
    return reader, metrics.meter('shop')


for name in ('AWS_EMF_NAMESPACE', 'AWS_LAMBDA_FUNCTION_NAME'):
    os.environ.pop(name, None)

with subtest('Counters'):
    reader, meter = setup(dimensions=['status'])
    orders = meter.create_counter('shop.orders', unit='{order}')
    total = meter.create_counter('shop.total', unit='s')
    is_deeply_ok(documents(reader), [], 'nothing recorded')
    orders.add(2, {'status': 'paid', 'shop': 1})
    orders.add(1, {'status': 'declined'})
    total.add(0.1)
    is_deeply_ok(
        documents(reader).map(summary),
        [
            ({'status': 'paid', 'shop': 1, 'shop.orders': 2}, [['status']], {'shop.orders': 'Count'}),
            ({'status': 'declined', 'shop.orders': 1}, [['status']], {'shop.orders': 'Count'}),
            ({'shop.total': 0.1}, [[]], {'shop.total': 'Seconds'}),
        ],
        'values since the start',
    )
    is_deeply_ok(documents(reader), [], 'nothing changed')
    orders.add(3, {'status': 'paid', 'shop': 1})
    total.add(0.2)
    is_deeply_ok(
        [summary(document)[0] for document in documents(reader)],
        [{'status': 'paid', 'shop': 1, 'shop.orders': 3}, {'shop.total': 0.2}],
        'differences',
    )

with subtest('A counter that starts again'):
    reader, meter = setup()
    value = 10
    meter.create_observable_counter('shop.reads', [lambda options: [Pyjo.Metrics.Observation(value)]])
    is_deeply_ok(summary(documents(reader)[0])[0], {'shop.reads': 10}, 'first value')
    value = 4
    is_deeply_ok(summary(documents(reader)[0])[0], {'shop.reads': 4}, 'whole value')

with subtest('Gauges and up-down counters'):
    reader, meter = setup()
    meter.create_gauge('shop.temperature', unit='Cel').set(21.5)
    queue = meter.create_up_down_counter('shop.queue', unit='{order}')
    queue.add(5)
    queue.add(-2)
    expected = ({'shop.temperature': 21.5, 'shop.queue': 3}, [[]], {'shop.temperature': 'None', 'shop.queue': 'Count'})
    is_deeply_ok(documents(reader).map(summary), [expected], 'values in a line')
    is_deeply_ok(documents(reader).map(summary), [expected], 'the same values again')
    meter.create_gauge('shop.broken').set(float('nan'))
    is_deeply_ok(documents(reader).map(summary), [expected], 'no value that is not a number')

with subtest('Histograms'):
    reader, meter = setup()
    duration = meter.create_histogram('shop.duration', unit='s', explicit_bucket_boundaries_advisory=[1, 2, 5])
    duration.record(1.2345)
    is_deeply_ok(summary(documents(reader)[0])[0], {'shop.duration': 1.2345}, 'one value')
    duration.record(0.5)
    is_deeply_ok(summary(documents(reader)[0])[0], {'shop.duration': 0.5}, 'exact difference of one value')
    is_deeply_ok(documents(reader), [], 'nothing recorded')

    recorded = [0.7, 1.5, 1.9, 3, 4, 9]
    for value in recorded:
        duration.record(value)
    values = documents(reader)[0]['shop.duration']
    is_ok(len(values), 6, 'number of the values')
    cmp_ok(abs(sum(values) - sum(recorded)), '<', 1e-9, 'sum of the values')
    is_deeply_ok(
        [sum(value > bound for bound in (1, 2, 5)) for value in values],
        [sum(value > bound for bound in (1, 2, 5)) for value in recorded],
        'buckets of the values',
    )
    ok(0.5 <= min(values) and max(values) <= 9, 'within the minimum and the maximum')

    for _ in range(3):
        duration.record(2)
    is_deeply_ok(documents(reader)[0]['shop.duration'], [2, 2, 2], 'values of a bound')

    for _ in range(250):
        duration.record(3)
    lengths = [len(document['shop.duration']) for document in documents(reader)]
    is_deeply_ok(lengths, [100, 100, 50], 'lines of a hundred values')

with subtest('Dimensions'):
    reader, meter = setup()
    calls = meter.create_counter('shop.calls')
    calls.add(1, {'http.route': '/orders', 'http.response.status_code': 200, 'http.request.method': 'GET'})
    fields, dimensions, _ = summary(documents(reader)[0])
    is_deeply_ok(dimensions, [['http.route', 'http.response.status_code']], 'route and status')
    is_ok(fields['http.response.status_code'], '200', 'string')
    is_ok(fields['http.request.method'], 'GET', 'other attribute is a field')

    reader, meter = setup(dimensions=['a', 'service.name'])
    calls = meter.create_counter('shop.calls')
    reader.metrics.resource = {'service.name': 'shop'}
    for value in ('/zażółć\n', '', ' ', True, 'x' * 2000):
        calls.add(1, {'a': value, 'b': 'ż'})
    got = documents(reader)
    is_ok(got[0]['a'], '/za%C5%BC%C3%B3%C5%82%C4%87%0A', 'printable ASCII')
    is_ok(got[0]['b'], 'ż', 'field as it is')
    is_ok(got[0]['service.name'], 'shop', 'attribute of the resource')
    sets = [document['_aws']['CloudWatchMetrics'][0]['Dimensions'][0] for document in got]
    is_deeply_ok(sets, [['a', 'service.name'], *[['service.name']] * 2, *[['a', 'service.name']] * 2], 'no blank ones')
    is_ok(got[3]['a'], 'true', 'boolean')
    is_ok(len(got[4]['a']), 1024, 'limit of the length')
    throws_ok(
        lambda: Pyjo.AWS.EmbeddedMetrics.new(dimensions=[str(i) for i in range(31)]), ValueError, 'too many dimensions'
    )

with subtest('Metrics of a line'):
    reader, meter = setup(exclude=['shop.excluded'])
    meter.create_counter('shop.excluded').add(1)
    for i in range(120):
        meter.create_counter(f'shop.counter{i}').add(1)
    reader.metrics.meter('other').create_counter('shop.counter0').add(7)
    got = documents(reader)
    counts = [len(document['_aws']['CloudWatchMetrics'][0]['Metrics']) for document in got]
    is_deeply_ok(counts, [100, 21], 'a hundred metrics at most')
    is_deeply_ok([document['shop.counter0'] for document in got], [1, 7], 'the same name of two meters')
    ok(not any('shop.excluded' in document for document in got), 'excluded metric')

with subtest('Namespace'):
    is_ok(Pyjo.AWS.EmbeddedMetrics.new().namespace, 'Pyjoyment', 'default')
    os.environ['AWS_LAMBDA_FUNCTION_NAME'] = 'function'
    is_ok(Pyjo.AWS.EmbeddedMetrics.new().namespace, 'function', 'function')
    os.environ['AWS_EMF_NAMESPACE'] = 'Environment'
    is_ok(Pyjo.AWS.EmbeddedMetrics.new().namespace, 'Environment', 'environment')
    is_ok(Pyjo.AWS.EmbeddedMetrics.new(namespace='Shop').namespace, 'Shop', 'option')

with subtest('Writing'):
    handle = io.StringIO()
    reader, meter = setup(handle=handle, namespace='Shop')
    is_ok(reader.write(), reader, 'chain')
    is_ok(handle.getvalue(), '', 'nothing to write')
    meter.create_counter('shop.orders').add(1, {'name': 'ż'})
    reader.write()
    like_ok(handle.getvalue(), r'^\{"name":"\\u017c","shop\.orders":1,"_aws":\{.*"Namespace":"Shop".*\}\n$', 'ASCII')

done_testing()
