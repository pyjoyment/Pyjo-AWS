Examples
========

The scripts of the directory ``examples`` of the repository, with the
credentials that the AWS CLI finds, of any kind, as
:mod:`Pyjo.AWS.Credentials.Chain` finds them.


Amazon S3
---------

A bucket of Amazon S3 as a website, with :mod:`Pyjo.AWS.Client` and the
calls of :mod:`Pyjo.AWS.Protocol.RestXML`, whose requests the actions await in
the event loop of the server, without an SDK of AWS: the content of an object,
as it comes, of a call whose protocol forwards it to the client, ``index.html``
of a folder, or the list of its folders and objects. ::

    uv run python examples/s3.py --profile myprofile --bucket mybucket daemon

.. include:: ../examples/s3.py
   :code: python


Metrics on Amazon ECS
---------------------

An application on Amazon ECS that sends its metrics to CloudWatch, with the
plugin of the distribution Pyjo-OpenTelemetry, the signature of
:meth:`~Pyjo.AWS.Client.Pyjo_AWS_Client.authorize` and the attributes of
:mod:`Pyjo.AWS.Resource`, without an agent. The directory of the example has the
OpenTofu that deploys it on Fargate, with a dashboard, and its ``README.md``
says how, and what it costs. ::

    uv run python examples/ecs_metrics/app/app.py daemon

.. include:: ../examples/ecs_metrics/app/app.py
   :code: python


Metrics on AWS Lambda
---------------------

An application on AWS Lambda whose metrics come to CloudWatch from the log of
the function, with :mod:`Pyjoyment.Plugin.CloudWatch`, without a request and
without a permission of its own. The directory of the example has the OpenTofu
that deploys it with a dashboard, and its ``README.md`` says how, and what it
costs. ::

    uv run python examples/lambda_metrics/function/app.py daemon

.. include:: ../examples/lambda_metrics/function/app.py
   :code: python
