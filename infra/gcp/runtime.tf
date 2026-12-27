resource "google_cloud_run_v2_service" "web" {
  count                = local.serve ? 1 : 0
  name                 = "${var.prefix}-web"
  location             = var.region
  labels               = local.labels
  deletion_protection  = true
  ingress              = "INGRESS_TRAFFIC_ALL"
  invoker_iam_disabled = false
  template {
    service_account                  = google_service_account.workload["runtime"].email
    execution_environment            = "EXECUTION_ENVIRONMENT_GEN2"
    timeout                          = "300s"
    max_instance_request_concurrency = 6
    session_affinity                 = true
    scaling {
      min_instance_count = 0
      max_instance_count = 3
    }
    containers {
      image = var.web_image
      ports { container_port = 8080 }
      resources {
        cpu_idle          = true
        startup_cpu_boost = true
        limits            = { cpu = "2", memory = "2Gi" }
      }
      startup_probe {
        period_seconds    = 10
        failure_threshold = 18
        timeout_seconds   = 5
        http_get {
          path = "/api/v1/health"
          port = 8080
        }
      }
      liveness_probe {
        period_seconds    = 30
        failure_threshold = 4
        timeout_seconds   = 8
        http_get {
          path = "/api/v1/health"
          port = 8080
        }
      }
      env {
        name  = "GEOMIND_REQUIRE_AUTH"
        value = "true"
      }
      env {
        name  = "GEOMIND_JOB_MODE"
        value = "disabled"
      }
      dynamic "env" {
        for_each = local.secrets
        content {
          name = env.value
          value_source {
            secret_key_ref {
              secret  = google_secret_manager_secret.config[env.key].secret_id
              version = lookup(var.secret_versions, env.key, "1")
            }
          }
        }
      }
      dynamic "volume_mounts" {
        for_each = local.sql ? [1] : []
        content {
          name       = "cloudsql"
          mount_path = "/cloudsql"
        }
      }
    }
    dynamic "volumes" {
      for_each = local.sql ? [1] : []
      content {
        name = "cloudsql"
        cloud_sql_instance { instances = [google_sql_database_instance.warehouse[0].connection_name] }
      }
    }
  }
  depends_on = [
    google_secret_manager_secret_iam_member.runtime, google_project_iam_member.cloudsql,
    google_sql_database.warehouse, google_artifact_registry_repository.images
  ]
}

resource "google_cloud_run_v2_service_iam_member" "invoker" {
  for_each = local.serve ? var.invokers : toset([])
  name     = google_cloud_run_v2_service.web[0].name
  location = var.region
  role     = "roles/run.invoker"
  member   = each.value
}

resource "google_monitoring_alert_policy" "web" {
  count        = local.serve ? 1 : 0
  display_name = "${var.prefix} - recurrent HTTP 5xx responses"
  combiner     = "OR"
  user_labels  = local.labels
  conditions {
    display_name = "Five or more server errors in five minutes"
    condition_threshold {
      filter = join(" AND ", [
        "resource.type = \"cloud_run_revision\"",
        "resource.labels.service_name = \"${google_cloud_run_v2_service.web[0].name}\"",
        "resource.labels.location = \"${var.region}\"",
        "metric.type = \"run.googleapis.com/request_count\"",
        "metric.labels.response_code_class = \"5xx\""
      ])
      duration        = "0s"
      comparison      = "COMPARISON_GT"
      threshold_value = 4
      aggregations {
        alignment_period     = "300s"
        per_series_aligner   = "ALIGN_SUM"
        cross_series_reducer = "REDUCE_SUM"
        group_by_fields      = ["resource.label.service_name"]
      }
    }
  }
  documentation {
    mime_type = "text/markdown"
    content   = "Inspect the failing revision and request IDs in Cloud Logging. Verify the image digest and secret versions. Restore traffic to the last healthy revision after testing it."
  }
}
