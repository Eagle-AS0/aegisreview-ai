# Upstash Redis — the job queue + rate-limit store for AegisReview AI.
# Provisioned as managed infrastructure; the app connects with REDIS_URL.
#
# Schema matches the current upstash/upstash provider
# (upstash_redis_database): database_name / platform / tls / eviction are
# the supported arguments; region is deprecated in favour of platform.
terraform {
  required_providers {
    upstash = {
      # CI validates against whatever the registry currently serves; the
      # first real apply pins exact versions in the never-committed lock file.
      source  = "upstash/upstash"
      version = ">= 1.0"
    }
  }
}

variable "name" {
  description = "Database name (e.g. aegisreview-redis-dev)."
  type        = string
}

variable "platform" {
  description = "Cloud provider of the database: `aws` or `gcp` (Upstash global regions)."
  type        = string
  default     = "aws"
}

variable "eviction" {
  description = "false keeps queue integrity — a scan job must never be evicted under memory pressure."
  type        = bool
  default     = false
}

resource "upstash_redis_database" "this" {
  database_name = var.name
  platform      = var.platform
  tls           = true
  eviction      = var.eviction
}

output "redis_url" {
  description = "Connection URL for REDIS_URL (rediss:// TLS). Secret material arrives via the Upstash provider; still inject through a secret store, not plaintext tfvars."
  value       = "rediss://default:${upstash_redis_database.this.password}@${upstash_redis_database.this.endpoint}"
  sensitive   = true
}

output "database_id" {
  value = upstash_redis_database.this.database_id
}
