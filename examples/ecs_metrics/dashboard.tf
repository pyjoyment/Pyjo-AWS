# The metrics of the application next to those that ECS has itself. The names of OpenTelemetry have dots, so PromQL takes
# them in quotes inside the braces, and an attribute of the resource is a label with the prefix "@resource."
locals {
  service = "\"@resource.service.name\"=\"${var.name}\""

  charts = [
    {
      title = "Orders per second, by status"
      query = "sum by (status) (rate({\"shop.orders\", ${local.service}}[5m]))"
    },
    {
      title = "Duration of 95% of the requests in seconds, by route"
      query = "histogram_quantile(0.95, sum by (\"http.route\") (rate({\"http.server.request.duration\", ${local.service}}[5m])))"
    },
    {
      title = "Memory of the workers in bytes"
      query = "sum by (\"@resource.service.instance.id\") ({\"process.memory.usage\", ${local.service}})"
    },
  ]
}

resource "aws_cloudwatch_dashboard" "this" {
  dashboard_name = var.name

  dashboard_body = jsonencode({
    widgets = concat(
      [
        for i, chart in local.charts : {
          type   = "chart"
          x      = i % 2 * 12
          y      = floor(i / 2) * 6
          width  = 12
          height = 6
          properties = {
            view   = "line"
            title  = chart.title
            region = var.region
            data = {
              queries = [{ id = "a", type = "cloudwatch-metrics", language = "PromQL", query = chart.query }]
            }
          }
        }
      ],
      [{
        type   = "metric"
        x      = 12
        y      = 6
        width  = 12
        height = 6
        properties = {
          view    = "timeSeries"
          title   = "CPU and memory of the service in percent, of ECS"
          region  = var.region
          period  = 60
          stat    = "Average"
          metrics = [for metric in ["CPUUtilization", "MemoryUtilization"] : ["AWS/ECS", metric, "ClusterName", var.name, "ServiceName", var.name]]
        }
      }],
    )
  })
}
