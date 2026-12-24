output "url" {
  description = "The Function URL of the function, for TEST_LAMBDA_METRICS_URL"
  value       = trimsuffix(aws_lambda_function_url.function.function_url, "/")
}

output "log_group" {
  description = "The log group of the function, for aws logs tail"
  value       = aws_cloudwatch_log_group.function.name
}

output "dashboard" {
  description = "The dashboard of the metrics in the console of CloudWatch"
  value       = "https://${var.region}.console.aws.amazon.com/cloudwatch/home?region=${var.region}#dashboards/dashboard/${aws_cloudwatch_dashboard.this.dashboard_name}"
}
