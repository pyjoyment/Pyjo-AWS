# Metrics of an application on AWS Lambda

`function/app.py` is an application of `Pyjoyment.Lite` on AWS Lambda whose
metrics come to CloudWatch, next to those that Lambda has of the function: the
orders of the application, and the duration of the requests by their routes. The
plugin `CloudWatch` writes them at the end of each invocation to the log of the
function, in the Embedded Metric Format, of which CloudWatch makes metrics, so
the function makes no request for them, and its role only writes the log.

The OpenTofu of this directory deploys the ZIP file of `generate lambda-zip` with
a Function URL and a dashboard of the metrics.

## Running locally

Outside of AWS Lambda the plugin does nothing, and the application is any other:

```sh
uv run python examples/lambda_metrics/function/app.py daemon
```

Its test calls the handler, and reads the lines of the metrics:

```sh
uv run python -m Pyjo.Prove -l t/examples/lambda_metrics.py
```

## Deploying to AWS

The generator writes `function/dist/function.zip`, which git ignores, with the
application, Pyjoyment and Pyjo-AWS of the checkout. It has no layers, as the
public layer of Pyjoyment has a released Pyjo-AWS, which would come before the
one of the checkout:

```sh
uv run --directory examples/lambda_metrics/function python app.py generate lambda-zip --arch arm64 --runtime python3.15 --no-layer
```

OpenTofu 1.13 deploys it with the credentials of the environment or of the
profile of `AWS_PROFILE`, to the region of the variable `region`,
`eu-central-1` by default:

```sh
tofu -chdir=examples/lambda_metrics init
tofu -chdir=examples/lambda_metrics apply
```

The test requests the function, which gives the dashboard some orders:

```sh
TEST_LAMBDA_METRICS_URL=$(tofu -chdir=examples/lambda_metrics output -raw url) \
  uv run python -m Pyjo.Prove -l t/examples/lambda_metrics.py
```

The output `dashboard` is the URL of the dashboard. The metrics are in the
namespace `Shop` of CloudWatch a minute or two later, and Logs Insights reads the
attributes that are not dimensions, in the log group of the output `log_group`:

```text
fields `http.route`, `http.request.method`, `http.server.request.duration`
| filter ispresent(`http.server.request.duration`)
```

A function that streams its responses is on the custom runtime, whose ZIP file
has Python too:

```sh
uv run --directory examples/lambda_metrics/function python app.py generate lambda-zip --arch arm64 --no-layer
tofu -chdir=examples/lambda_metrics apply -var runtime=provided.al2023 -var invoke_mode=RESPONSE_STREAM
```

`-var log_format=JSON` is the other log format of Lambda.

The resources go away with the command below, and the metrics at the end of
their retention:

```sh
tofu -chdir=examples/lambda_metrics destroy
```

## Cost

AWS bills each combination of the values of the dimensions as a custom metric,
and the bytes of the log, as the
[pricing of CloudWatch](https://aws.amazon.com/cloudwatch/pricing/) says. The
fewer `dimensions` of the plugin, the fewer metrics. A function without requests
costs nothing.
