data "aws_iam_policy_document" "assume" {
  statement {
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["ecs-tasks.amazonaws.com"]
    }
  }
}

# The role of ECS itself, which pulls the image and writes the log
resource "aws_iam_role" "execution" {
  name               = "${var.name}-execution"
  assume_role_policy = data.aws_iam_policy_document.assume.json
}

resource "aws_iam_role_policy_attachment" "execution" {
  role       = aws_iam_role.execution.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
}

# The role of the application, which only writes metrics
resource "aws_iam_role" "task" {
  name               = "${var.name}-task"
  assume_role_policy = data.aws_iam_policy_document.assume.json
}

data "aws_iam_policy_document" "task" {
  statement {
    actions   = ["cloudwatch:PutMetricData"]
    resources = ["*"]
  }
}

resource "aws_iam_role_policy" "task" {
  name   = "metrics"
  role   = aws_iam_role.task.id
  policy = data.aws_iam_policy_document.task.json
}

resource "aws_cloudwatch_log_group" "this" {
  name              = "/ecs/${var.name}"
  retention_in_days = 7
}

resource "aws_ecs_cluster" "this" {
  name = var.name
}

resource "aws_ecs_task_definition" "this" {
  family                   = var.name
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = 256
  memory                   = 512
  execution_role_arn       = aws_iam_role.execution.arn
  task_role_arn            = aws_iam_role.task.arn

  runtime_platform {
    cpu_architecture        = var.architecture
    operating_system_family = "LINUX"
  }

  container_definitions = jsonencode([{
    name      = "app"
    image     = "${aws_ecr_repository.this.repository_url}@${docker_registry_image.app.sha256_digest}"
    essential = true

    portMappings = [{ containerPort = 8080, hostPort = 8080, protocol = "tcp" }]

    environment = [for name, value in {
      AWS_REGION                  = var.region
      OTEL_EXPORTER_OTLP_ENDPOINT = "https://monitoring.${var.region}.amazonaws.com"
      OTEL_METRIC_EXPORT_INTERVAL = var.export_interval * 1000
      OTEL_SERVICE_NAME           = var.name
      PYJO_LOG_FORMAT             = "json"
      PYJO_MODE                   = "production"
      PYJO_WORKERS                = var.workers
    } : { name = name, value = tostring(value) }]

    # ECS does not read the HEALTHCHECK of the image. A new task replaces one that does not answer
    healthCheck = {
      command     = ["CMD", "python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/health/live', timeout=2)"]
      interval    = 30
      retries     = 3
      startPeriod = 30
      timeout     = 5
    }

    # The graceful stop of the Dockerfile and the last export after it, in the time between TERM and KILL
    stopTimeout = 30

    logConfiguration = {
      logDriver = "awslogs"
      options = {
        awslogs-group         = aws_cloudwatch_log_group.this.name
        awslogs-region        = var.region
        awslogs-stream-prefix = "app"
      }
    }
  }])
}

resource "aws_ecs_service" "this" {
  name                  = var.name
  cluster               = aws_ecs_cluster.this.id
  task_definition       = aws_ecs_task_definition.this.arn
  launch_type           = "FARGATE"
  desired_count         = var.tasks
  wait_for_steady_state = true

  network_configuration {
    assign_public_ip = true
    security_groups  = [aws_security_group.this.id]
    subnets          = aws_subnet.public[*].id
  }

  # A deployment whose tasks do not start is rolled back
  deployment_circuit_breaker {
    enable   = true
    rollback = true
  }

  depends_on = [
    aws_iam_role_policy.task,
    aws_iam_role_policy_attachment.execution,
    aws_route_table_association.public,
    aws_vpc_security_group_egress_rule.https,
  ]
}
