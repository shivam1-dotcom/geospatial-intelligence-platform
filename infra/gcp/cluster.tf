resource "google_compute_network" "workloads" {
  count                   = local.gke ? 1 : 0
  name                    = "${var.prefix}-network"
  auto_create_subnetworks = false
  depends_on              = [google_project_service.api]
}

resource "google_compute_subnetwork" "workloads" {
  count                    = local.gke ? 1 : 0
  network                  = google_compute_network.workloads[0].id
  name                     = "${var.prefix}-subnet"
  ip_cidr_range            = "10.84.0.0/20"
  region                   = var.region
  private_ip_google_access = true
  secondary_ip_range {
    range_name    = "pods"
    ip_cidr_range = "10.85.0.0/16"
  }
  secondary_ip_range {
    range_name    = "services"
    ip_cidr_range = "10.84.16.0/20"
  }
}

resource "google_service_account" "nodes" {
  count        = local.gke ? 1 : 0
  account_id   = "${var.prefix}-nodes"
  display_name = "GeoMind GKE nodes"
  depends_on   = [google_project_service.api]
}

resource "google_project_iam_member" "nodes" {
  count   = local.gke ? 1 : 0
  project = var.project_id
  member  = "serviceAccount:${google_service_account.nodes[0].email}"
  role    = "roles/container.defaultNodeServiceAccount"
}

resource "google_artifact_registry_repository_iam_member" "nodes" {
  count      = local.gke ? 1 : 0
  repository = google_artifact_registry_repository.images[0].repository_id
  location   = var.region
  member     = "serviceAccount:${google_service_account.nodes[0].email}"
  role       = "roles/artifactregistry.reader"
}

resource "google_container_cluster" "workers" {
  count               = local.gke ? 1 : 0
  name                = "${var.prefix}-workers"
  location            = var.region
  resource_labels     = local.labels
  enable_autopilot    = true
  deletion_protection = true
  network             = google_compute_network.workloads[0].id
  subnetwork          = google_compute_subnetwork.workloads[0].id
  networking_mode     = "VPC_NATIVE"
  ip_allocation_policy {
    cluster_secondary_range_name  = "pods"
    services_secondary_range_name = "services"
  }
  control_plane_endpoints_config {
    dns_endpoint_config { allow_external_traffic = true }
    ip_endpoints_config { enabled = false }
  }
  private_cluster_config { enable_private_nodes = true }
  release_channel { channel = "REGULAR" }
  cluster_autoscaling {
    auto_provisioning_defaults {
      service_account = google_service_account.nodes[0].email
      oauth_scopes    = ["https://www.googleapis.com/auth/cloud-platform"]
    }
  }
  depends_on = [google_project_iam_member.nodes, google_artifact_registry_repository_iam_member.nodes]
}
