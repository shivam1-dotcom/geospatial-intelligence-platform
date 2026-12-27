variable "project_id" {
  description = "ID of a dedicated existing GCP project. No project is created here."
  type        = string
  default     = "geomind-example"
  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{4,28}[a-z0-9]$", var.project_id))
    error_message = "Specify a valid project ID."
  }
}

variable "region" {
  type        = string
  description = "Region for the dataset, private buckets, compute and registry."
  default     = "us-east1"
}

variable "enabled" {
  type        = bool
  default     = false
  description = "Explicit opt-in for billable resources. Keep false in a local checkout."
}

variable "prefix" {
  description = "Short label for this isolated deployment."
  type        = string
  default     = "geomind"
  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{1,13}[a-z0-9]$", var.prefix))
    error_message = "Use 3 to 15 lowercase characters and no trailing hyphen."
  }
}

variable "enable_sql" {
  description = "Add a protected Cloud SQL instance. Upgrade its database and provision the reader separately."
  default     = false
  type        = bool
}

variable "enable_gke" {
  description = "Optionally create a regional Autopilot cluster for the API and workers."
  default     = false
  type        = bool
}

variable "serve" {
  description = "Create the authenticated Cloud Run service after building an image and loading secrets."
  default     = false
  type        = bool
}

variable "web_image" {
  type        = string
  description = "Immutable Artifact Registry URI of the combined web and API image."
  default     = ""
  validation {
    condition     = var.web_image == "" || can(regex("^[a-z0-9-]+-docker[.]pkg[.]dev/[a-z0-9_./-]+@sha256:[0-9a-f]{64}$", var.web_image))
    error_message = "Use a digest-pinned Artifact Registry image."
  }
}

variable "secret_versions" {
  description = "Pin numeric Secret Manager versions after securely provisioning their contents."
  type        = map(string)
  default     = {}
  validation {
    condition     = alltrue([for k, v in var.secret_versions : contains(["viewer", "operator", "reader"], k) && can(regex("^[1-9][0-9]*$", v))])
    error_message = "Only numeric secret versions for viewer, operator or reader are supported."
  }
}

variable "invokers" {
  description = "Explicit individual, group or service account invokers for the application."
  type        = set(string)
  default     = []
  validation {
    condition     = alltrue([for principal in var.invokers : can(regex("^(user|group|serviceAccount):[^@ ]+@[^@ ]+$", principal))])
    error_message = "Specify named IAM principals. Broad public grants are prohibited."
  }
}

variable "training_image" {
  type        = string
  description = "Optional training image digest URI to render a Vertex AI CustomJob configuration."
  default     = ""
  validation {
    condition     = var.training_image == "" || can(regex("^[a-z0-9-]+-docker[.]pkg[.]dev/[a-z0-9_./-]+@sha256:[0-9a-f]{64}$", var.training_image))
    error_message = "Use a digest-pinned Artifact Registry image."
  }
}
