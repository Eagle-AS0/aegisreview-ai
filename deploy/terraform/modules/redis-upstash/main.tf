# Upstash Redis — the job queue + rate-limit store for AegisReview AI.
# Provisioned as managed infrastructure; the app connects with REDIS_URL.
terraform {
  required_providers {
    upstash = {
      source  = "upstash/upstash"
      # CI validates against whatever the registry currently serves; the first
      # real apply pins exact versions in the (never-committed) lock file.
      version = ">= 1.0"
    }
  }
}

variable "name" {
  description = "Database name (e.g. aegisreview-redis-dev)."
  type        = string
}

variable "region" {
  description = "Upstash region slug, close to the deployment (e.g. eu-central1, us-east1)."
  type        = string
  default     = "eu-central1"
}

variable "port" {
  description = "REST vs TCP: Upstash exposes both; the app uses TCP with redis-py."
  type        = number
  default     = 6379
}

variable "eviction" {
  description = "false keeps queue integrity — a scan job must never be evicted under memory pressure."
  type        = bool
  default     = false
}

resource "upstash_redis_database" "this" {
  name          = var.name
  region        = var.region
  port          = var.port
  eviction      = var.eviction
  tls           = true
  rest_protocol = "https"
}

output "redis_url" {
  description = "Connection URL for REDIS_URL (rediss:// TLS). Secret material arrives via the Upstash provider; still inject through a secret store, not plaintext tfvars."
  value       = "rediss://default:${upstash_redis_database.this.password}@${upstash_redis_database.this.endpoint}:${upstash_redis_database.this.port}"
  sensitive   = true
}

output "database_id" {
  value = upstash_redis_database.this.database_id
}
