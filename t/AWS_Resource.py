import Pyjo.AWS.Credentials.Chain
import Pyjo.AWS.Credentials.InstanceMetadata
import Pyjo.AWS.Resource
import Pyjo.File
import Pyjo.IOLoop.Server
import Pyjo.Metrics
import Pyjo.Metrics.Export
import Pyjo.UserAgent

from Pyjo.JSON import encode_json
from Pyjo.Test import *
from Pyjo.Util import b64url_encode

import contextlib
import os
import re
import socket
import subprocess
import sys
import time


# The attributes of the platforms of AWS, against the metadata endpoints in a process of their own, as in
# t/AWS_Credentials_Metadata.py, whose paths the test gives

tmp = Pyjo.File.tempdir()

SERVER = tmp.child('server.py').spew("""\
from Pyjoyment.Lite import *

app.log.level = 'fatal'
paths = {}
calls = []
fail = [0]


@put('/paths')
def paths_action(c):
    paths.clear()
    paths.update(c.req.json('/paths'))
    fail[0] = c.req.json('/fail')
    calls.clear()
    c.render(json={})


@get('/calls')
def calls_action(c):
    c.render(json=calls)


@put('/latest/api/token')
def token(c):
    c.render(text='token')


@get('/<*name>')
def value(c):
    name = c.param('name')
    calls.append(name)
    if fail[0]:
        fail[0] -= 1
        return c.rendered(500)
    if name.startswith('latest/') and c.req.headers.header('X-aws-ec2-metadata-token') != 'token':
        return c.rendered(401)
    if name not in paths:
        return c.rendered(404)
    if isinstance(paths[name], str):
        return c.render(text=paths[name])
    c.render(json=paths[name])


app.start()
""")

port = Pyjo.IOLoop.Server.object.generate_port()
base = f'http://127.0.0.1:{port}'
closed = f'http://127.0.0.1:{Pyjo.IOLoop.Server.object.generate_port()}'
server = subprocess.Popen(
    [sys.executable, str(SERVER), 'daemon', '-l', base], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
)
deadline = time.monotonic() + 30
while True:
    try:
        socket.create_connection(('127.0.0.1', port), timeout=1).close()
        break
    except OSError:
        if time.monotonic() > deadline or server.poll() is not None:
            server.kill()
            raise
        time.sleep(0.1)

control = Pyjo.UserAgent.new(max_connections=0, metrics=Pyjo.Metrics.new())


def calls():
    return control.get(f'{base}/calls').res.json()


@contextlib.contextmanager
def platform(paths, fail=0, **values):
    control.put(f'{base}/paths', json={'paths': paths, 'fail': fail})
    saved = dict(os.environ)
    try:
        for name in [name for name in os.environ if name.startswith(('AWS_', 'ECS_'))]:
            del os.environ[name]
        files = {'AWS_CONFIG_FILE': str(tmp.child('config')), 'AWS_SHARED_CREDENTIALS_FILE': str(tmp.child('none'))}
        os.environ.update({'AWS_EC2_METADATA_SERVICE_ENDPOINT': base, **files, **values})
        yield
    finally:
        os.environ.clear()
        os.environ.update(saved)


def detect(**options):
    return Pyjo.AWS.Resource.new(**{'token_file': str(tmp.child('missing')), **options}).detect()


# The documents have more fields than those that the attributes take
CONTAINER = {
    'DockerId': 'cd189a933e5849daa93386466019ab50-2495160603',
    'Name': 'app',
    'DockerName': 'app',
    'ContainerARN': 'arn:aws:ecs:eu-central-1:123456789012:container/shop/cd189a93/05966557',
    'LogDriver': 'awslogs',
    'LogOptions': {'awslogs-group': '/ecs/shop', 'awslogs-region': 'eu-central-1'},
}
TASK = {
    'Cluster': 'arn:aws:ecs:eu-central-1:123456789012:cluster/shop',
    'TaskARN': 'arn:aws:ecs:eu-central-1:123456789012:task/shop/cd189a933e5849daa93386466019ab50',
    'Family': 'shop',
    'Revision': '3',
    'AvailabilityZone': 'eu-central-1b',
    'LaunchType': 'FARGATE',
    'Containers': [CONTAINER],
}
IDENTITY = {
    'accountId': '123456789012',
    'region': 'eu-central-1',
    'availabilityZone': 'eu-central-1a',
    'instanceId': 'i-1234567890abcdef0',
    'instanceType': 't4g.micro',
    'privateIp': '10.0.0.1',
}

try:
    with subtest('Elastic Container Service'):
        paths = {'v4/1': CONTAINER, 'v4/1/task': TASK}
        expected = {
            'cloud.provider': 'aws',
            'cloud.platform': 'aws_ecs',
            'cloud.account.id': '123456789012',
            'cloud.region': 'eu-central-1',
            'cloud.availability_zone': 'eu-central-1b',
            'container.name': 'app',
            'container.id': 'cd189a933e5849daa93386466019ab50-2495160603',
            'aws.ecs.container.arn': 'arn:aws:ecs:eu-central-1:123456789012:container/shop/cd189a93/05966557',
            'aws.ecs.cluster.arn': 'arn:aws:ecs:eu-central-1:123456789012:cluster/shop',
            'aws.ecs.launchtype': 'fargate',
            'aws.ecs.task.arn': 'arn:aws:ecs:eu-central-1:123456789012:task/shop/cd189a933e5849daa93386466019ab50',
            'aws.ecs.task.family': 'shop',
            'aws.ecs.task.revision': '3',
        }
        with platform(paths, ECS_CONTAINER_METADATA_URI_V4=f'{base}/v4/1'):
            is_deeply_ok(detect(), expected, 'task')
            is_deeply_ok(calls(), ['v4/1', 'v4/1/task'], 'requests')
            results = []
            Pyjo.AWS.Resource.new().detect_p().then(results.append).wait()
            is_deeply_ok(results, [expected], 'non-blocking')
        with platform(
            {**paths, 'v4/1/task': {**TASK, 'Cluster': 'shop'}}, ECS_CONTAINER_METADATA_URI_V4=f'{base}/v4/1'
        ):
            is_ok(detect()['aws.ecs.cluster.arn'], expected['aws.ecs.cluster.arn'], 'a cluster of its name')
        with platform(paths, fail=2, ECS_CONTAINER_METADATA_URI_V4=f'{base}/v4/1'):
            is_deeply_ok(detect(), expected, 'after two attempts that failed')
        with platform({'v4/1': {}, 'v4/1/task': {}}, ECS_CONTAINER_METADATA_URI_V4=f'{base}/v4/1'):
            is_deeply_ok(detect(), {'cloud.provider': 'aws', 'cloud.platform': 'aws_ecs'}, 'without the fields')
        with platform({}, ECS_CONTAINER_METADATA_URI_V4=f'{base}/v4/1'):
            throws_ok(detect, re.compile(r'^Cannot get the metadata of the task of ECS of .*/v4/1: 404'), 'no document')
        with platform({}, ECS_CONTAINER_METADATA_URI_V4=closed):
            throws_ok(detect, re.compile(r'^Cannot get the metadata of the task of ECS of '), 'no endpoint')

    with subtest('Elastic Kubernetes Service'):

        def token(issuer):
            return str(tmp.child('token').spew(f'e30.{b64url_encode(encode_json({"iss": issuer}))}.c2ln'))

        issuer = 'https://oidc.eks.eu-central-1.amazonaws.com/id/0123456789ABCDEF0123456789ABCDEF'
        eks = {'cloud.provider': 'aws', 'cloud.platform': 'aws_eks', 'cloud.region': 'eu-central-1'}
        with platform({}):
            is_deeply_ok(detect(token_file=token(issuer)), eks, 'pod')
            is_deeply_ok(calls(), [], 'no requests')
        with platform({}, AWS_EC2_METADATA_DISABLED='true'):
            for issuer in ('https://kubernetes.default.svc.cluster.local', 'https://oidc.eks.example.com/id/0', None):
                is_deeply_ok(detect(token_file=token(issuer)), {}, f'the issuer {issuer}')
            for text in ('', 'token', 'a.b.c', 'e30.W10.c2ln'):
                is_deeply_ok(detect(token_file=str(tmp.child('token').spew(text))), {}, f'the token "{text}"')

    with subtest('Elastic Compute Cloud'):
        paths = {
            'latest/dynamic/instance-identity/document': IDENTITY,
            'latest/meta-data/hostname': 'ip-10-0-0-1.eu-central-1.compute.internal',
        }
        ec2 = {
            'cloud.provider': 'aws',
            'cloud.platform': 'aws_ec2',
            'cloud.account.id': '123456789012',
            'cloud.region': 'eu-central-1',
            'cloud.availability_zone': 'eu-central-1a',
            'host.id': 'i-1234567890abcdef0',
            'host.name': 'ip-10-0-0-1.eu-central-1.compute.internal',
            'host.type': 't4g.micro',
        }
        with platform(paths):
            is_deeply_ok(detect(), ec2, 'instance')

    with subtest('Elsewhere'):
        with platform({}):
            is_deeply_ok(detect(), {}, 'a metadata service that is not of AWS')
        with platform({}, AWS_EC2_METADATA_SERVICE_ENDPOINT=closed):
            is_deeply_ok(detect(), {}, 'no metadata service')
        with platform(paths, AWS_EC2_METADATA_DISABLED='true'):
            is_deeply_ok(detect(), {}, 'AWS_EC2_METADATA_DISABLED')
            is_deeply_ok(calls(), [], 'no requests')

    # The requests to the metadata endpoints are not in the metrics of an application
    with subtest('Metrics'):
        reader = Pyjo.Metrics.Export.MetricReader.new()
        role = {'AccessKeyId': 'AKID', 'SecretAccessKey': 'secret', 'Token': 'token'}
        security = 'latest/meta-data/iam/security-credentials/'
        instance = {**paths, security: 'web', f'{security}web': role}
        environments = (
            ('EC2', {}),
            (
                'ECS',
                {'AWS_CONTAINER_CREDENTIALS_FULL_URI': f'{base}/v2', 'ECS_CONTAINER_METADATA_URI_V4': f'{base}/v4/1'},
            ),
        )
        Pyjo.Metrics.singleton.add_reader(reader)
        for name, env in environments:
            with platform({**instance, 'v2': role, 'v4/1': CONTAINER, 'v4/1/task': TASK}, **env):
                detect()
                chain = Pyjo.AWS.Credentials.Chain.new(ua=Pyjo.UserAgent.new(metrics=Pyjo.Metrics.new()))
                is_ok(chain.credentials().access_key_id, 'AKID', f'credentials of {name}')
                is_deeply_ok(list(reader.collect().resource_metrics[0].scope_metrics), [], f'no requests of {name}')
        with platform(instance):
            Pyjo.AWS.Credentials.Chain.new().credentials()
            is_ok(len(reader.collect().resource_metrics[0].scope_metrics), 1, 'requests of the default user agent')
        reader.shutdown()
finally:
    server.terminate()
    server.wait()

done_testing()
