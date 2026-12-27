# Plan only. Terraform uses the installed provider schema with generated values.
mock_provider "google" {}

run "off" {
  command = plan
  assert {
    condition = (length(google_project_service.api) == 0
      && length(google_storage_bucket.store) == 0 && length(google_bigquery_table.releases) == 0
      && length(google_cloud_run_v2_service.web) == 0 && length(google_container_cluster.workers) == 0
      && length(google_sql_database_instance.warehouse) == 0 && length(google_service_account.workload) == 0
    && length(google_secret_manager_secret.config) == 0 && length(google_pubsub_topic.events) == 0)
    error_message = "A default plan must not enable a service, deployment, database, bucket or topic."
  }
}

run "foundation" {
  command = plan
  variables {
    enabled    = true
    project_id = "geomind-validation-102"
  }
  assert {
    condition = (length(google_storage_bucket.store) == 2
      && alltrue([for bucket in google_storage_bucket.store : bucket.public_access_prevention == "enforced" && bucket.uniform_bucket_level_access && !bucket.force_destroy])
      && length(google_sql_database_instance.warehouse) == 0 && length(google_container_cluster.workers) == 0
      && length(google_cloud_run_v2_service.web) == 0 && length(google_secret_manager_secret.config) == 2
    && google_bigquery_table.releases["zone_days"].require_partition_filter)
    error_message = "The first stage must be private and cannot launch servers or compute clusters."
  }
}

run "combined" {
  command = plan
  variables {
    enabled         = true
    project_id      = "geomind-validation-102"
    enable_sql      = true
    enable_gke      = true
    serve           = true
    invokers        = ["group:analysts@example.org"]
    secret_versions = { viewer = "1", operator = "1", reader = "2" }
    web_image       = "us-east1-docker.pkg.dev/geomind-validation-102/geomind/web@sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
    training_image  = "us-east1-docker.pkg.dev/geomind-validation-102/geomind/train@sha256:bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
  }
  assert {
    condition = (google_cloud_run_v2_service.web[0].invoker_iam_disabled == false
      && google_cloud_run_v2_service.web[0].template[0].scaling[0].max_instance_count == 3
      && google_container_cluster.workers[0].enable_autopilot
      && google_sql_database_instance.warehouse[0].settings[0].connector_enforcement == "REQUIRED"
      && length(google_cloud_run_v2_service_iam_member.invoker) == 1
    && length(google_secret_manager_secret.config) == 3 && length(google_monitoring_alert_policy.web) == 1)
    error_message = "The optional deployment must preserve authentication, scaling limits and monitoring."
  }
}

run "reject_open_access" {
  command = plan
  variables { invokers = ["allUsers"] }
  expect_failures = [var.invokers]
}

run "reject_mutable_image" {
  command = plan
  variables { web_image = "us-east1-docker.pkg.dev/geomind-validation-102/geomind/web:latest" }
  expect_failures = [var.web_image]
}

run "reject_incomplete_release" {
  command = plan
  variables {
    enabled         = true
    project_id      = "geomind-validation-102"
    serve           = true
    enable_sql      = true
    secret_versions = { viewer = "1", operator = "1" }
    invokers        = ["group:analysts@example.org"]
    web_image       = "us-east1-docker.pkg.dev/geomind-validation-102/geomind/web@sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
  }
  expect_failures = [terraform_data.configuration]
}
