variable "project" {
  description = "ID of an existing Google Cloud project used only for this pilot."
  type        = string
}

variable "region" {
  description = "Indian region for the service, images, secrets and app logs."
  type        = string
  default     = "asia-south1"

  validation {
    condition     = contains(["asia-south1", "asia-south2"], var.region)
    error_message = "Use an Indian region: asia-south1 (Mumbai) or asia-south2 (Delhi)."
  }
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
