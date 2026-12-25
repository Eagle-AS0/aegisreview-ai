# Production environment — AegisReview AI on Vercel + Upstash Redis.
#
# State: REMOTE ONLY. Configure a backend before any plan:
#   terraform {
#     backend "s3" { … }            # or "remote" (Terraform Cloud / HCP)
#   }
# Never keep local state files; never commit *.tfstate (see .gitignore).
#
# Credentials: VERCEL_API_TOKEN / UPSTASH_CLOUD_API_KEY arrive from the
# environment (CI secrets or Terraform Cloud variable sets) — never tfvars.
terraform {
  required_version = ">= 1.6"
}

provider "vercel" {
  api_token = var.vercel_api_token
}

provider "upstash" {
  cloud_api_key = var.upstash_api_key
}

module "redis" {
  source = "../../modules/redis-upstash"
  name   = "aegisreview-redis-production"
  region = var.redis_region
}

module "vercel" {
  source                = "../../modules/vercel-project"
  project_name          = "aegisreview-ai"
  environment_variables = {
    REDIS_URL = {
      value     = module.redis.redis_url
      target    = ["production", "preview"]
      sensitive = true
    }
    JOB_STALE_SECONDS = {
      value     = "1800"
      target    = ["production"]
      sensitive = false
    }
  }
}
