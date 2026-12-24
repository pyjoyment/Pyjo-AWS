# The metrics of the application next to those that Lambda has itself. A search finds the metrics of every value of the
# dimensions, of the namespace that app.py names
locals {
  charts = [
    {
      title  = "Orders, by status"
      search = "SEARCH('{Shop,status} MetricName=\"shop.orders\"', 'Sum', 60)"
    },
    {
      title  = "Duration of 95% of the requests in seconds, by route and status"
      search = "SEARCH('{Shop,http.route,http.response.status_code} MetricName=\"http.server.request.duration\"', 'p95', 60)"
    },
  ]
}

resource "aws_cloudwatch_dashboard" "this" {
  dashboard_name = var.name

  dashboard_body = jsonencode({
    widgets = concat(
      [
        for i, chart in local.charts : {
          type   = "metric"
          x      = i * 12
          y      = 0
          width  = 12
          height = 6
          properties = {
            view    = "timeSeries"
            title   = chart.title
            region  = var.region
            metrics = [[{ expression = chart.search, id = "e1", label = "" }]]
          }
        }
      ],
      [{
        type   = "metric"
        x      = 0
        y      = 6
        width  = 12
        height = 6
        properties = {
          view    = "timeSeries"
          title   = "Invocations and errors of the function, of Lambda"
          region  = var.region
          period  = 60
          stat    = "Sum"
          metrics = [for metric in ["Invocations", "Errors"] : ["AWS/Lambda", metric, "FunctionName", var.name]]
        }
      }],
    )
  })
}
