variable "vercel_api_token" {
  type        = string
  sensitive   = true
  description = "Vercel API token (from CI secrets / Terraform Cloud)."
}

variable "upstash_api_key" {
  type        = string
  sensitive   = true
  description = "Upstash cloud API key."
}

variable "redis_region" {
  description = "Upstash region slug close to the deployment."
  type        = string
  default     = "eu-central1"
}
