resource "google_storage_bucket_iam_member" "model_reader" {
  count  = local.enabled ? 1 : 0
  bucket = google_storage_bucket.store["models"].name
  role   = "roles/storage.objectViewer"
  member = "serviceAccount:${google_service_account.workload["training"].email}"
}

output "foundation" {
  value = local.enabled ? {
    registry     = local.registry
    data         = google_storage_bucket.store["lake"].url
    models       = google_storage_bucket.store["models"].url
    bigquery     = google_bigquery_dataset.nyc[0].dataset_id
    event_topic  = google_pubsub_topic.events[0].id
    subscription = google_pubsub_subscription.analytics[0].id
    secrets      = { for k, s in google_secret_manager_secret.config : k => s.secret_id }
  } : null
}

output "application" {
  description = "IAM-protected combined dashboard and API service."
  value       = local.serve ? google_cloud_run_v2_service.web[0].uri : null
}

output "cloudsql" {
  value = local.sql ? google_sql_database_instance.warehouse[0].connection_name : null
}

output "cluster" {
  value = local.gke ? google_container_cluster.workers[0].name : null
}

output "custom_job" {
  description = "Configuration for a manually submitted training job. It is never submitted by Terraform."
  value = local.enabled && var.training_image != "" ? {
    serviceAccount = google_service_account.workload["training"].email
    scheduling     = { timeout = "1800s" }
    workerPoolSpecs = [{
      machineSpec  = { machineType = "n1-standard-4" }
      replicaCount = "1"
      containerSpec = {
        imageUri = var.training_image
        command  = ["python", "-m", "infra.gcp.candidate"]
        args     = ["--bucket", google_storage_bucket.store["models"].name]
      }
    }]
  } : null
}
