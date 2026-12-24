# The image of the Dockerfile of "generate dockerfile" in the directory of the application, in a registry of its own.
# Its tag is the hash of the files of the application, so that the same files change nothing, and a change of them is
# a new image and a new deployment of the service
locals {
  app      = "${path.module}/app"
  platform = var.architecture == "ARM64" ? "linux/arm64" : "linux/amd64"

  files = setunion(
    fileset(local.app, "**/*.{py,ep,html,css,js,toml,lock}"),
    ["Dockerfile", ".dockerignore"],
  )
  hash = sha256(join("", [for file in local.files : "${file}:${filesha256("${local.app}/${file}")}"]))
}

resource "aws_ecr_repository" "this" {
  name                 = var.name
  image_tag_mutability = "IMMUTABLE"
  force_delete         = true
}

resource "docker_image" "app" {
  name     = "${aws_ecr_repository.this.repository_url}:${lower(var.architecture)}-${substr(local.hash, 0, 12)}"
  platform = local.platform

  build {
    context  = local.app
    platform = local.platform
  }
}

# An image of an older deployment stays in the registry, until the registry goes away
resource "docker_registry_image" "app" {
  name          = docker_image.app.name
  keep_remotely = true
}
