"""
Pyjo.AWS.Resource - Attributes of the platform of AWS
=====================================================
::

    from Pyjo.AWS.Resource import Resource

    print(Resource().detect())

    # Or import the module, as in Google Python Style Guide

    import Pyjo.AWS.Resource

    Pyjo.AWS.Resource.new().detect_p().then(lambda attributes: print(attributes.get('cloud.region'))).wait()

:mod:`Pyjo.AWS.Resource` tells where the program runs on AWS, with the
`attributes of the resource <https://opentelemetry.io/docs/specs/semconv/resource/>`_
of OpenTelemetry, from the environment and the metadata endpoints, as the
resource detectors of AWS for the SDK of OpenTelemetry do.

Every platform has ``cloud.provider``, ``aws``, ``cloud.platform`` and
``cloud.region``, and those of its own:

Elastic Container Service, ``aws_ecs``
    ``cloud.account.id``, ``cloud.availability_zone``, ``container.name``,
    ``container.id``, ``aws.ecs.container.arn``, ``aws.ecs.cluster.arn``,
    ``aws.ecs.launchtype``, ``aws.ecs.task.arn``, ``aws.ecs.task.family`` and
    ``aws.ecs.task.revision``, on Fargate and on EC2.

Elastic Kubernetes Service, ``aws_eks``
    Nothing else, as only the API of Kubernetes knows the cluster and the pod,
    whose manifest gives their names in ``OTEL_RESOURCE_ATTRIBUTES``.

Elastic Compute Cloud, ``aws_ec2``
    ``cloud.account.id``, ``cloud.availability_zone``, ``host.id``,
    ``host.name`` and ``host.type``.

The metrics of an application of :mod:`Pyjoyment` get them once its server has
started, before the first export, and the attributes that they have already, as
of ``OTEL_RESOURCE_ATTRIBUTES``, stay as they are: ::

    @app.hook('after_server_start')
    async def after_server_start(server, app):
        attributes = await Pyjo.AWS.Resource.new().detect_p()
        app.metrics.resource = {**attributes, **app.metrics.resource}

See also
--------

:mod:`Pyjo.AWS.Client`, :mod:`Pyjo.AWS.Credentials.InstanceMetadata`,
:mod:`Pyjo.Metrics`, https://pyjoyment.dev.

Classes
-------
"""

import Pyjo.Base
import Pyjo.Exception
import Pyjo.Metrics
import Pyjo.Promise
import Pyjo.Steps
import Pyjo.UserAgent

from Pyjo.JSON import decode_json
from Pyjo.Util import b64url_decode, getenv

from .Credentials import InstanceMetadata

import re

from typing import Any, cast


TOKEN_FILE = '/var/run/secrets/kubernetes.io/serviceaccount/token'
"""The token of the service account of a pod of Kubernetes."""

# The issuer of the tokens of a cluster of EKS, which has its region
_EKS = re.compile(r'https://oidc\.eks\.([a-z0-9-]+)\.amazonaws\.com(?:\.cn)?/id/[A-F0-9]+')

_IDENTITY = '/latest/dynamic/instance-identity/document'
_HOSTNAME = '/latest/meta-data/hostname'


class Pyjo_AWS_Resource(Pyjo.Base.object):
    """
    :mod:`Pyjo.AWS.Resource` inherits all attributes and methods from
    :mod:`Pyjo.Base` and implements the following new ones.
    """

    def __init__(
        self,
        *,
        attempts: int = 3,
        metadata: InstanceMetadata.object | None = None,
        token_file: str = TOKEN_FILE,
        ua: Pyjo.UserAgent.object | None = None,
    ) -> None:
        """::

            resource = Pyjo.AWS.Resource.new()
            resource = Pyjo.AWS.Resource.new(metadata=Pyjo.AWS.Credentials.InstanceMetadata.new(timeout=2, attempts=3))

        Construct a new :mod:`Pyjo.AWS.Resource` object.
        """
        self.attempts = attempts
        """::

            attempts = resource.attempts

        The number of the attempts of a request to the metadata endpoint of ECS
        that fails, 3 by default.
        """

        self.metadata = metadata or InstanceMetadata.new(metrics=Pyjo.Metrics.new())
        """::

            metadata = resource.metadata

        The instance metadata of EC2, a new
        :mod:`Pyjo.AWS.Credentials.InstanceMetadata` object by default, of whose
        environment variables ``AWS_EC2_METADATA_DISABLED=true`` turns it off.
        """

        self.token_file = token_file
        """::

            path = resource.token_file

        The file of the token of the service account of Kubernetes, whose issuer
        tells EKS, :data:`TOKEN_FILE` by default.
        """

        self.ua = ua or Pyjo.UserAgent.new(
            connect_timeout=2, inactivity_timeout=2, max_connections=0, metrics=Pyjo.Metrics.new()
        )
        """::

            ua = resource.ua

        The user agent of the metadata endpoint of ECS, by default a new one with
        a short timeout, whose requests are in no metrics, as those that get the
        attributes would be.
        """

    def detect(self) -> dict[str, Any]:
        """::

            attributes = resource.detect()

        The attributes of the platform, blocking, or an empty dictionary outside
        of AWS, or a :mod:`Pyjo.Exception` of a metadata endpoint of ECS that does
        not answer. Outside of ECS and EKS, it asks for the instance metadata of
        EC2, which takes the time of its attempts where there is none.
        """
        return self._steps().run(self.ua)

    def detect_p(self) -> Pyjo.Promise.object:
        """::

            promise = resource.detect_p()

        Same as :meth:`detect`, but non-blocking, and returns a
        :mod:`Pyjo.Promise` object.
        """
        return self._steps().run_p(self.ua)

    def _steps(self) -> Pyjo.Steps.object[dict[str, Any]]:
        return Pyjo.Steps.Steps(self._detect())

    async def _detect(self) -> dict[str, Any]:
        if url := getenv('ECS_CONTAINER_METADATA_URI_V4'):
            platform = await self._container_service(url)
        else:
            platform = self._kubernetes_service() or await self._compute_cloud()
        if platform is None:
            return {}
        return {name: value for name, value in {'cloud.provider': 'aws', **platform}.items() if value is not None}

    async def _container_service(self, url: str) -> dict[str, Any]:
        container, task = await self._get(url), await self._get(f'{url}/task')

        # arn:aws:ecs:eu-central-1:123456789012:task/shop/0123456789abcdef, and a cluster that is its name or its ARN
        arn = str(task.get('TaskARN') or '')
        region, account = (arn.split(':') + [''] * 5)[3:5]
        cluster = task.get('Cluster')
        if cluster and not str(cluster).startswith('arn:'):
            cluster = f'{arn.rpartition(":")[0]}:cluster/{cluster}'
        return {
            'cloud.platform': 'aws_ecs',
            'cloud.account.id': account or None,
            'cloud.region': region or None,
            'cloud.availability_zone': task.get('AvailabilityZone'),
            'container.name': container.get('Name'),
            'container.id': container.get('DockerId'),
            'aws.ecs.container.arn': container.get('ContainerARN'),
            'aws.ecs.cluster.arn': cluster,
            'aws.ecs.launchtype': str(task['LaunchType']).lower() if task.get('LaunchType') else None,
            'aws.ecs.task.arn': arn or None,
            'aws.ecs.task.family': task.get('Family'),
            'aws.ecs.task.revision': task.get('Revision'),
        }

    # A document of the metadata endpoint of the task, which may take a moment at the start of the task
    async def _get(self, url: str) -> dict[str, Any]:
        error = ''
        for _ in range(max(self.attempts, 1)):
            try:
                tx = await Pyjo.Steps.Request.new(self.ua.build_tx('GET', url), self.ua)
            except Pyjo.Exception.object as e:
                error = e.message
                continue
            if tx.res.code == 200 and isinstance(data := tx.res.json(), dict):
                return cast(dict[str, Any], data)
            error = str(tx.res.code)
        raise Pyjo.Exception.new(f'Cannot get the metadata of the task of ECS of {url}: {error}')

    # The issuer of the token of the service account, which is not verified, as nothing but the attributes depend on it
    def _kubernetes_service(self) -> dict[str, Any] | None:
        try:
            with open(self.token_file, encoding='utf-8') as f:
                payload: Any = decode_json(b64url_decode(f.read().split('.')[1]))
        except (OSError, IndexError, ValueError, Pyjo.Exception.object):
            return None
        issuer = cast(dict[str, Any], payload).get('iss') if isinstance(payload, dict) else None
        if (match := _EKS.fullmatch(str(issuer))) is None:
            return None
        return {'cloud.platform': 'aws_eks', 'cloud.region': match[1]}

    async def _compute_cloud(self) -> dict[str, Any] | None:
        if (texts := await self.metadata.texts(_IDENTITY, _HOSTNAME)) is None or texts[0] is None:
            return None
        identity: Any = decode_json(texts[0])
        return {
            'cloud.platform': 'aws_ec2',
            'cloud.account.id': identity.get('accountId'),
            'cloud.region': identity.get('region'),
            'cloud.availability_zone': identity.get('availabilityZone'),
            'host.id': identity.get('instanceId'),
            'host.name': texts[1],
            'host.type': identity.get('instanceType'),
        }


new = Pyjo_AWS_Resource.new
object = Pyjo_AWS_Resource
Resource = Pyjo_AWS_Resource
