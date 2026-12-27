locals {
  enabled = var.enabled && var.project_id != "geomind-example"
  sql     = local.enabled && var.enable_sql
  serve   = local.enabled && var.serve
  gke     = local.enabled && var.enable_gke
  labels  = { application = "geomind", stack = var.prefix }
  services = toset(concat(
    [
      "aiplatform.googleapis.com",
      "artifactregistry.googleapis.com",
      "bigquery.googleapis.com",
      "iam.googleapis.com",
      "logging.googleapis.com",
      "monitoring.googleapis.com",
      "pubsub.googleapis.com",
      "run.googleapis.com",
      "secretmanager.googleapis.com",
      "storage.googleapis.com",
    ],
    var.enable_sql ? ["sqladmin.googleapis.com"] : [],
    var.enable_gke ? ["compute.googleapis.com", "container.googleapis.com"] : []
  ))
  secrets = merge(
    { viewer = "GEOMIND_VIEWER_KEY", operator = "GEOMIND_OPERATOR_KEY" },
    var.enable_sql ? { reader = "GEOMIND_ANALYTICS_DSN" } : {}
  )
  registry = "${var.region}-docker.pkg.dev/${var.project_id}/${var.prefix}/"
}

resource "terraform_data" "configuration" {
  count = var.enabled ? 1 : 0
  input = var.project_id
  lifecycle {
    precondition {
      condition     = var.project_id != "geomind-example"
      error_message = "Set an existing dedicated project ID before enabling cloud resources."
    }
    precondition {
      condition = !var.serve || (
        startswith(var.web_image, local.registry)
        && length(var.invokers) > 0
        && alltrue([for k in keys(local.secrets) : contains(keys(var.secret_versions), k)])
      )
      error_message = "Serving needs a digest in this registry, private invokers and all required secret versions."
    }
    precondition {
      condition     = var.training_image == "" || startswith(var.training_image, local.registry)
      error_message = "Use a training image in this deployment's registry."
    }
  }
}

resource "google_project_service" "api" {
  for_each           = local.enabled ? local.services : toset([])
  project            = var.project_id
  service            = each.key
  disable_on_destroy = false
  depends_on         = [terraform_data.configuration]
}

resource "google_service_account" "workload" {
  for_each     = local.enabled ? toset(["runtime", "training"]) : toset([])
  account_id   = "${var.prefix}-${each.key}"
  display_name = "GeoMind ${each.key}"
  depends_on   = [google_project_service.api]
}

resource "google_artifact_registry_repository" "images" {
  count         = local.enabled ? 1 : 0
  location      = var.region
  repository_id = var.prefix
  format        = "DOCKER"
  labels        = local.labels
  docker_config { immutable_tags = true }
  depends_on = [google_project_service.api]
}

resource "google_storage_bucket" "store" {
  for_each                    = local.enabled ? toset(["lake", "models"]) : toset([])
  name                        = "${var.project_id}-${var.prefix}-${each.key}"
  location                    = var.region
  labels                      = local.labels
  public_access_prevention    = "enforced"
  uniform_bucket_level_access = true
  force_destroy               = false
  versioning { enabled = true }
  depends_on = [google_project_service.api]
}

resource "google_storage_bucket_iam_member" "model_writer" {
  count  = local.enabled ? 1 : 0
  bucket = google_storage_bucket.store["models"].name
  role   = "roles/storage.objectCreator"
  member = "serviceAccount:${google_service_account.workload["training"].email}"
}

resource "google_pubsub_topic" "events" {
  count                      = local.enabled ? 1 : 0
  name                       = "${var.prefix}-historical"
  labels                     = local.labels
  message_retention_duration = "86400s"
  depends_on                 = [google_project_service.api]
}

resource "google_pubsub_subscription" "analytics" {
  count                      = local.enabled ? 1 : 0
  name                       = "${var.prefix}-analytics"
  topic                      = google_pubsub_topic.events[0].id
  ack_deadline_seconds       = 60
  message_retention_duration = "86400s"
  enable_message_ordering    = true
  labels                     = local.labels
  retry_policy {
    minimum_backoff = "10s"
    maximum_backoff = "600s"
  }
}

resource "google_secret_manager_secret" "config" {
  for_each  = local.enabled ? local.secrets : {}
  secret_id = "${var.prefix}-${each.key}"
  labels    = local.labels
  replication {
    auto {}
  }
  depends_on = [google_project_service.api]
}

resource "google_secret_manager_secret_iam_member" "runtime" {
  for_each  = local.enabled ? local.secrets : {}
  secret_id = google_secret_manager_secret.config[each.key].id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.workload["runtime"].email}"
}
