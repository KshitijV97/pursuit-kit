output "email_origin" {
  description = "Predicted service origin (E). Compare it with the deployed service before using it."
  value       = "https://${var.service}-${data.google_project.this.number}.${var.region}.run.app"

  precondition {
    condition     = length("${var.service}-${data.google_project.this.number}") <= 63
    error_message = "The service name is too long for a predictable Cloud Run URL."
  }
}

output "image_repository" {
  description = "Pass this to build.py --push."
  value       = "${var.region}-docker.pkg.dev/${var.project}/${google_artifact_registry_repository.images.repository_id}/pursuit-kit"
}

output "runtime_account" {
  description = "Pass this to release.py --runtime-account."
  value       = google_service_account.runtime.email
}

output "bootstrap_account" {
  description = "Pass this to bootstrap.py --bootstrap-account."
  value       = google_service_account.bootstrap.email
}
