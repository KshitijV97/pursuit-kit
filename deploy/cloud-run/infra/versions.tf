terraform {
  required_version = ">= 1.8"

  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 7.0"
    }
  }
}

provider "google" {
  project = var.project
  region  = var.region

  # The budget API needs a quota project when you sign in as a person.
  billing_project       = var.project
  user_project_override = true
}
