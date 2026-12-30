# Runs offline with a mocked provider: tofu test
mock_provider "google" {
  mock_data "google_project" {
    defaults = {
      number = "123456789012"
    }
  }
}

variables {
  project         = "pursuit-kit-test"
  region          = "us-east1"
  billing_account = "000000-000000-000000"
}

run "identities_and_origin" {
  command = apply

  override_resource {
    target = google_service_account.runtime
    values = { member = "serviceAccount:runtime" }
  }

  override_resource {
    target = google_service_account.bootstrap
    values = { member = "serviceAccount:bootstrap" }
  }

  assert {
    condition     = google_secret_manager_secret_iam_member.reader["pursuit-email-db-admin"].member == "serviceAccount:bootstrap"
    error_message = "Only the bootstrap identity may read the provisioner login."
  }

  assert {
    condition = alltrue([
      for name in ["pursuit-email-db", "pursuit-email-supabase", "pursuit-email-cookie"] :
      google_secret_manager_secret_iam_member.reader[name].member == "serviceAccount:runtime"
    ])
    error_message = "The runtime identity must read exactly its own three secrets."
  }

  assert {
    condition     = output.email_origin == "https://pursuit-kit-email-123456789012.us-east1.run.app"
    error_message = "The predicted origin does not match Cloud Run's documented format."
  }
}
