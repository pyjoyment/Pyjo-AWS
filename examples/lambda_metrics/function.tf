# The ZIP file of "generate lambda-zip --no-layer" in the directory of the function, which is the same for the same
# files, so that a new build changes only what has changed
locals {
  zip = "${path.module}/function/dist/function.zip"
}

# The role of the function, which only writes its log: CloudWatch makes the metrics of it
resource "aws_iam_role" "function" {
  name = var.name

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "lambda.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })
}

resource "aws_iam_role_policy_attachment" "function" {
  role       = aws_iam_role.function.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"
}

resource "aws_cloudwatch_log_group" "function" {
  name              = "/aws/lambda/${var.name}"
  retention_in_days = 1
}

resource "aws_lambda_function" "function" {
  function_name    = var.name
  role             = aws_iam_role.function.arn
  runtime          = var.runtime
  architectures    = [var.architecture]
  handler          = "app.handler"
  filename         = local.zip
  source_code_hash = filebase64sha256(local.zip)
  memory_size      = 256
  timeout          = 10

  environment {
    variables = {
      # The invoke mode of the Function URL, which the function does not learn from its invocations
      PYJO_LAMBDA_INVOKE_MODE = var.invoke_mode

      PYJO_MODE = "production"
    }
  }

  logging_config {
    log_format = var.log_format
    log_group  = aws_cloudwatch_log_group.function.name
  }

  depends_on = [aws_iam_role_policy_attachment.function]
}

# A Function URL of the public, without an authorization, which needs the permissions of both actions
resource "aws_lambda_function_url" "function" {
  function_name      = aws_lambda_function.function.function_name
  authorization_type = "NONE"
  invoke_mode        = var.invoke_mode
}

resource "aws_lambda_permission" "url" {
  statement_id           = "AllowFunctionURL"
  action                 = "lambda:InvokeFunctionUrl"
  function_name          = aws_lambda_function.function.function_name
  principal              = "*"
  function_url_auth_type = "NONE"
}

resource "aws_lambda_permission" "url_invoke" {
  statement_id             = "AllowInvokeFromFunctionURL"
  action                   = "lambda:InvokeFunction"
  function_name            = aws_lambda_function.function.function_name
  principal                = "*"
  invoked_via_function_url = true
}
