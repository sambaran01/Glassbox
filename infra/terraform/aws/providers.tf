provider "aws" {
  region = var.aws_region

  default_tags {
    tags = {
      Project     = "Glassbox"
      Environment = "restricted-demo"
      ManagedBy   = "Terraform"
    }
  }
}
