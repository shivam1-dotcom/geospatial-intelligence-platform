resource "google_bigquery_dataset" "nyc" {
  count                      = local.enabled ? 1 : 0
  dataset_id                 = "${replace(var.prefix, "-", "_")}_nyc"
  description                = "GeoMind historical taxi aggregates and polygons in WGS84"
  location                   = var.region
  delete_contents_on_destroy = false
  labels                     = local.labels
  depends_on                 = [google_project_service.api]
}

locals {
  tables = {
    zone_days = {
      dataset_id    = "STRING"
      zone_id       = "INTEGER"
      local_day     = "DATE"
      is_weekend    = "BOOLEAN"
      recorded      = "INTEGER"
      covered_bins  = "INTEGER"
      expected_bins = "INTEGER"
    }
    zone_shapes = {
      dataset_id    = "STRING"
      zone_id       = "INTEGER"
      zone_name     = "STRING"
      borough       = "STRING"
      geometry_json = "STRING"
      anchor_lon    = "FLOAT"
      anchor_lat    = "FLOAT"
    }
  }
}

resource "google_bigquery_table" "releases" {
  for_each                 = local.enabled ? local.tables : {}
  dataset_id               = google_bigquery_dataset.nyc[0].dataset_id
  table_id                 = each.key
  deletion_protection      = true
  clustering               = ["dataset_id", "zone_id"]
  labels                   = local.labels
  require_partition_filter = each.key == "zone_days"
  dynamic "time_partitioning" {
    for_each = each.key == "zone_days" ? [1] : []
    content {
      type  = "DAY"
      field = "local_day"
    }
  }
  schema = jsonencode([for col, dtype in each.value : {
    name = col, type = dtype, mode = col == "recorded" ? "NULLABLE" : "REQUIRED"
  }])
}

resource "google_bigquery_table" "spatial" {
  count               = local.enabled ? 1 : 0
  dataset_id          = google_bigquery_dataset.nyc[0].dataset_id
  table_id            = "zone_geography"
  deletion_protection = true
  labels              = local.labels
  view {
    use_legacy_sql = false
    query          = <<-SQL
      SELECT dataset_id, zone_id, zone_name, borough,
             ST_GEOGFROMGEOJSON(geometry_json) AS boundary,
             ST_GEOGPOINT(anchor_lon, anchor_lat) AS anchor
      FROM `${var.project_id}.${google_bigquery_dataset.nyc[0].dataset_id}.${google_bigquery_table.releases["zone_shapes"].table_id}`
    SQL
  }
}

resource "google_sql_database_instance" "warehouse" {
  count               = local.sql ? 1 : 0
  name                = "${var.prefix}-postgres"
  region              = var.region
  database_version    = "POSTGRES_17"
  deletion_protection = true
  settings {
    tier                        = "db-custom-2-7680"
    edition                     = "ENTERPRISE"
    availability_type           = "ZONAL"
    disk_size                   = 20
    disk_autoresize             = true
    disk_autoresize_limit       = 64
    disk_type                   = "PD_SSD"
    user_labels                 = local.labels
    deletion_protection_enabled = true
    connector_enforcement       = "REQUIRED"
    ip_configuration {
      ipv4_enabled = true
      ssl_mode     = "ENCRYPTED_ONLY"
    }
    backup_configuration {
      enabled                        = true
      point_in_time_recovery_enabled = true
      transaction_log_retention_days = 7
      start_time                     = "04:00"
      backup_retention_settings {
        retention_unit   = "COUNT"
        retained_backups = 14
      }
    }
  }
  depends_on = [google_project_service.api]
}

resource "google_sql_database" "warehouse" {
  count           = local.sql ? 1 : 0
  name            = "geomind"
  instance        = google_sql_database_instance.warehouse[0].name
  deletion_policy = "PREVENT"
}

resource "google_project_iam_member" "cloudsql" {
  count   = local.sql ? 1 : 0
  project = var.project_id
  role    = "roles/cloudsql.client"
  member  = "serviceAccount:${google_service_account.workload["runtime"].email}"
}
