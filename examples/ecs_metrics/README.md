# Metrics of an application on Amazon ECS

`app/app.py` is an application of `Pyjoyment.Lite` on Amazon ECS that sends its
metrics to CloudWatch, next to those that ECS has of the service: the orders of
the application, the requests by their routes, and the memory of its workers.
The plugin `OpenTelemetry` of
[Pyjo-OpenTelemetry](https://github.com/pyjoyment/Pyjo-OpenTelemetry) sends
them with OTLP to the endpoint of CloudWatch, signed by `Pyjo.AWS.Client` and
with the attributes of `Pyjo.AWS.Resource`, without an agent or a collector in a
container next to the application, and without an SDK.

The OpenTofu of this directory deploys it on Fargate: the image of
`generate dockerfile` in a registry of its own, a network with public subnets, a
role that only writes metrics, and a dashboard of them.

## Running locally

Without `OTEL_EXPORTER_OTLP_ENDPOINT` the application sends nothing:

```sh
uv run python examples/ecs_metrics/app/app.py daemon
```

Its test runs it against the endpoints of a task and a CloudWatch of its own:

```sh
uv run python -m Pyjo.Prove -l t/examples/ecs_metrics.py
```

## Deploying to AWS

The generator writes `Dockerfile` and `.dockerignore` to the directory `app`,
which git ignores:

```sh
uv run --directory examples/ecs_metrics/app python app.py generate dockerfile --port 8080 --graceful-timeout 15 --user app
```

OpenTofu 1.13 deploys it with the credentials of the environment or of the
profile of `AWS_PROFILE`, to the region of the variable `region`,
`eu-central-1` by default. The Docker of this machine builds the image, for the
architecture of the variable `architecture`, `ARM64` by default, and pushes it
with the same credentials:

```sh
tofu -chdir=examples/ecs_metrics init
tofu -chdir=examples/ecs_metrics apply
```

The tag of the image is the hash of the files of the application, so a change of
them deploys the service again, and the same files change nothing.

A task has a public address of its own, which changes with each task, as the
example has no load balancer, and no TLS. The AWS CLI finds it:

```sh
name=$(tofu -chdir=examples/ecs_metrics output -raw cluster)
export AWS_REGION=$(tofu -chdir=examples/ecs_metrics output -raw region)
task=$(aws ecs list-tasks --cluster "$name" --query 'taskArns[0]' --output text)
interface=$(aws ecs describe-tasks --cluster "$name" --tasks "$task" \
  --query "tasks[0].attachments[0].details[?name=='networkInterfaceId'].value" --output text)
address=$(aws ec2 describe-network-interfaces --network-interface-ids "$interface" \
  --query 'NetworkInterfaces[0].Association.PublicIp' --output text)
TEST_ECS_METRICS_URL=http://$address:8080 uv run python -m Pyjo.Prove -l t/examples/ecs_metrics.py
```

The other variables are `allowed_cidrs`, the addresses that reach the service,
`tasks`, `workers` and `export_interval`.

The output `dashboard` is the URL of the dashboard. Query Studio of CloudWatch
has the metrics too, with PromQL. A name of OpenTelemetry has dots, so it goes
in quotes inside the braces, and an attribute of the resource has the prefix
`@resource.`:

```promql
sum by (status) (rate({"shop.orders", "@resource.service.name"="pyjoyment-metrics"}[5m]))
```

The resources go away with the command below, and the metrics at the end of
their retention:

```sh
tofu -chdir=examples/ecs_metrics destroy
```

## Cost

AWS bills the task for all its life, also without requests, its public address,
and the bytes of the metrics that CloudWatch takes, without a compression, as
the [pricing of CloudWatch](https://aws.amazon.com/cloudwatch/pricing/) says of
the metrics of OpenTelemetry. The longer `export_interval` and the fewer
`workers` and `tasks`, the fewer bytes, as each worker sends metrics of its own.
