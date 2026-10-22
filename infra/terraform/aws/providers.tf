provider "aws" {
  region = var.aws_region

  default_tags {
    tags = {
      Project     = "Glassbox"
      Environment = "public-invited-demo"
      ManagedBy   = "Terraform"
    }
  }
}
