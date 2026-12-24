output "cluster" {
  description = "The name of the cluster and of the service, for the commands of the AWS CLI"
  value       = aws_ecs_service.this.name
}

output "dashboard" {
  description = "The dashboard of the metrics in CloudWatch"
  value       = "https://${var.region}.console.aws.amazon.com/cloudwatch/home?region=${var.region}#dashboards/dashboard/${aws_cloudwatch_dashboard.this.dashboard_name}"
}

output "image" {
  description = "The image of the service"
  value       = docker_registry_image.app.name
}

output "log" {
  description = "The log of the tasks, for aws logs tail"
  value       = aws_cloudwatch_log_group.this.name
}

output "region" {
  description = "The region of the resources, for the commands of the AWS CLI"
  value       = var.region
}
