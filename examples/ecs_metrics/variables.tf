variable "region" {
  description = "The region of the resources, whose CloudWatch has the metrics"
  type        = string
  default     = "eu-central-1"
}

variable "name" {
  description = "The name of the service, of its image and of the other resources"
  type        = string
  default     = "pyjoyment-metrics"
}

variable "architecture" {
  description = "The architecture of the image and of Fargate, ARM64 or X86_64"
  type        = string
  default     = "ARM64"

  validation {
    condition     = contains(["ARM64", "X86_64"], var.architecture)
    error_message = "The architecture is ARM64 or X86_64."
  }
}

variable "allowed_cidrs" {
  description = "The addresses that reach the service, which has no TLS"
  type        = list(string)
  default     = ["0.0.0.0/0"]
}

variable "tasks" {
  description = "The number of the tasks, each of which is billed for all its life"
  type        = number
  default     = 1
}

variable "workers" {
  description = "The number of the workers of the server in each task"
  type        = number
  default     = 2
}

variable "export_interval" {
  description = "The time between two exports of the metrics in seconds, whose bytes AWS bills"
  type        = number
  default     = 60
}
