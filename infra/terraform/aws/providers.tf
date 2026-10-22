provider "aws" {
  allowed_account_ids = ["876982715945"]
  region              = var.aws_region

  default_tags {
    tags = {
      Project     = "Glassbox"
      Environment = "public-invited-demo"
      ManagedBy   = "Terraform"
    }
  }
}
