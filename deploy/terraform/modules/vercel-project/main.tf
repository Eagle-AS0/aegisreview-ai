# Vercel project wiring for AegisReview AI: the web app + serverless API.
# Deployments are driven by the GitHub integration (preview per PR, production
# on main); Terraform owns the PROJECT and its environment variables only.
terraform {
  required_providers {
    vercel = {
      source  = "vercel/vercel"
      # CI validates against whatever the registry currently serves; the first
      # real apply pins exact versions in the (never-committed) lock file.
      version = ">= 1.0"
    }
  }
}

variable "project_name" {
  type    = string
  default = "aegisreview-ai"
}

variable "framework" {
  type    = string
  default = null
}

variable "environment_variables" {
  description = "Map of env var name -> {value, target, sensitive}. Values must come from a secret store (Terraform Cloud variables, CI secrets) — never committed tfvars."
  type = map(object({
    value     = string
    target    = list(string)
    sensitive = optional(bool, false)
  }))
  default = {}
}

resource "vercel_project" "this" {
  name      = var.project_name
  framework = var.framework
  git_repository = {
    type = "github"
    repo = "Eagle-AS0/aegisreview-ai"
  }
}

resource "vercel_project_environment_variable" "vars" {
  for_each   = var.environment_variables
  project_id = vercel_project.this.id
  key        = each.key
  value      = each.value.value
  target     = each.value.target
  sensitive  = each.value.sensitive
}

output "project_id" {
  value = vercel_project.this.id
}
