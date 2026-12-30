# Everything Cloud Run needs before the first release. The service and the
# bootstrap job stay in release.py and bootstrap.py, which pin the image digest,
# Git SHA and secret versions for each release.

data "google_project" "this" {
  project_id = var.project
}

resource "google_project_service" "api" {
  for_each = toset([
    "artifactregistry.googleapis.com",
    "billingbudgets.googleapis.com",
    "iam.googleapis.com",
    "logging.googleapis.com",
    "run.googleapis.com",
    "secretmanager.googleapis.com",
  ])

  service            = each.value
  disable_on_destroy = false
}

resource "google_artifact_registry_repository" "images" {
  repository_id = "pursuit"
  location      = var.region
  format        = "DOCKER"
  description   = "Pursuit Kit release images"

  # Keep recent releases for rollback and delete the rest to stay near the free storage allowance.
  cleanup_policies {
    id     = "keep-recent"
    action = "KEEP"

    most_recent_versions {
      keep_count = 3
    }
  }

  cleanup_policies {
    id     = "delete-old"
    action = "DELETE"

    condition {
      older_than = "2592000s" # 30 days
    }
  }

  depends_on = [google_project_service.api]
}

# Separate identities: the runtime can never read the provisioner's database login.
resource "google_service_account" "runtime" {
  account_id   = "pursuit-runtime"
  display_name = "Pursuit Kit web service"
  depends_on   = [google_project_service.api]
}

resource "google_service_account" "bootstrap" {
  account_id   = "pursuit-bootstrap"
  display_name = "Pursuit Kit one-time schema job"
  depends_on   = [google_project_service.api]
}

locals {
  # Secret name => the only service account allowed to read it.
  secrets = {
    "pursuit-email-db"       = google_service_account.runtime.member
    "pursuit-email-supabase" = google_service_account.runtime.member
    "pursuit-email-cookie"   = google_service_account.runtime.member
    "pursuit-email-db-admin" = google_service_account.bootstrap.member
  }
}

# Empty containers only. Add values by hand so they never reach OpenTofu state.
resource "google_secret_manager_secret" "app" {
  for_each  = local.secrets
  secret_id = each.key

  replication {
    auto {}
  }

  depends_on = [google_project_service.api]
}

resource "google_secret_manager_secret_iam_member" "reader" {
  for_each  = local.secrets
  secret_id = google_secret_manager_secret.app[each.key].id
  role      = "roles/secretmanager.secretAccessor"
  member    = each.value
}

# Request URLs can hold sign-in codes and download links, so never store them.
resource "google_logging_project_exclusion" "requests" {
  name        = "pursuit-cloud-run-requests"
  description = "Drop Cloud Run request logs, whose URLs can contain sign-in codes"
  filter      = "resource.type=\"cloud_run_revision\" AND log_id(\"run.googleapis.com/requests\")"
  depends_on  = [google_project_service.api]
}

resource "google_billing_budget" "pilot" {
  billing_account = var.billing_account
  display_name    = "Pursuit Kit email pilot"

  budget_filter {
    projects = ["projects/${data.google_project.this.number}"]
  }

  amount {
    specified_amount {
      units = tostring(var.monthly_budget)
    }
  }

  dynamic "threshold_rules" {
    for_each = [0.2, 0.5, 1.0]

    content {
      threshold_percent = threshold_rules.value
    }
  }

  depends_on = [google_project_service.api]
}
