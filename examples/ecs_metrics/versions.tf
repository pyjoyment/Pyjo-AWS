terraform {
  required_version = "~> 1.13.0"

  # The providers are not locked, so that they are the newest of their versions
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
    docker = {
      source  = "kreuzwerker/docker"
      version = "~> 4.0"
    }
  }
}

# The credentials of the environment or of the profile of AWS_PROFILE
provider "aws" {
  region = var.region

  default_tags {
    tags = {
      Name = var.name
    }
  }
}

# The token of the registry of the images, which is ephemeral, so that the state does not have it
ephemeral "aws_ecr_authorization_token" "this" {}

# The Docker of this machine, which builds the image and pushes it
provider "docker" {
  registry_auth {
    address  = split("/", aws_ecr_repository.this.repository_url)[0]
    username = ephemeral.aws_ecr_authorization_token.this.user_name
    password = ephemeral.aws_ecr_authorization_token.this.password
  }
}
