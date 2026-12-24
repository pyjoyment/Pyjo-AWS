variable "name" {
  description = "The name of the function and of the other resources"
  type        = string
  default     = "pyjoyment-lambda-metrics"
}

variable "region" {
  description = "The region of the resources"
  type        = string
  default     = "eu-central-1"
}

variable "architecture" {
  description = "The architecture of the function, the one of \"generate lambda-zip --arch\""
  type        = string
  default     = "arm64"
}

variable "runtime" {
  description = "The runtime of the function, the one of \"generate lambda-zip --runtime\""
  type        = string
  default     = "python3.15"
}

variable "invoke_mode" {
  description = "The invoke mode of the Function URL, BUFFERED, or RESPONSE_STREAM on the runtime provided.al2023, as the runtime of Python does not stream"
  type        = string
  default     = "BUFFERED"

  validation {
    condition     = var.invoke_mode == "BUFFERED" || var.runtime == "provided.al2023"
    error_message = "Only the runtime provided.al2023 streams."
  }
}

variable "log_format" {
  description = "The format of the log of the function, Text or JSON"
  type        = string
  default     = "Text"
}
