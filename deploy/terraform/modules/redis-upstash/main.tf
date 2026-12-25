# Upstash Redis — the job queue + rate-limit store for AegisReview AI.
# Provisioned as managed infrastructure; the app connects with REDIS_URL.
#
# Schema matches the released upstash/upstash provider (v2.x,
# upstash_redis_database): database_name and region are required, tls and
# eviction optional; platform exists only on the unreleased main branch.
terraform {
  required_providers {
    upstash = {
      # CI validates against the latest registry release; the first real
      # apply pins the exact version in the never-committed lock file.
      source  = "upstash/upstash"
      version = ">= 1.0"
    }
  }
}

variable "name" {
  description = "Database name (e.g. aegisreview-redis-dev)."
  type        = string
}

variable "region" {
  description = "Upstash region slug close to the deployment (e.g. eu-central1, us-east1)."
  type        = string
}

variable "eviction" {
  description = "false keeps queue integrity — a scan job must never be evicted under memory pressure."
  type        = bool
  default     = false
}

resource "upstash_redis_database" "this" {
  database_name = var.name
  region        = var.region
  tls           = true
  eviction      = var.eviction
}

output "redis_url" {
  description = "Connection URL for REDIS_URL (rediss:// TLS). Secret material arrives via the Upstash provider; still inject through a secret store, not plaintext tfvars."
  value       = "rediss://default:${upstash_redis_database.this.password}@${upstash_redis_database.this.endpoint}:${upstash_redis_database.this.port}"
  sensitive   = true
}

output "database_id" {
  value = upstash_redis_database.this.database_id
}
