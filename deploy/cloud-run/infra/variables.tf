variable "project" {
  description = "ID of an existing Google Cloud project used only for this pilot."
  type        = string
}

variable "region" {
  description = "Cloud Run and Artifact Registry region, close to the Supabase project."
  type        = string
}

variable "billing_account" {
  description = "Billing account ID linked to the project, such as 000000-000000-000000."
  type        = string
  sensitive   = true
}

variable "service" {
  description = "Cloud Run service name. release.py creates the service itself."
  type        = string
  default     = "pursuit-kit-email"
}

variable "monthly_budget" {
  description = "Alert threshold in the billing account's currency. This is an alert, not a spending cap."
  type        = number
  default     = 5
}
