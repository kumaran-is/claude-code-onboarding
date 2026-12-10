# GCP Resilience & Disaster Recovery Reference

## RTO/RPO Targets by Tier

| Tier | RTO | RPO | GCP Pattern |
|------|-----|-----|-------------|
| Critical (payments, auth) | < 1 hour | < 15 min | Multi-region Cloud Run + Cloud SQL HA + Firestore multi-region |
| Standard (core APIs) | < 4 hours | < 1 hour | Single-region Cloud Run + Cloud SQL with PITR |
| Non-critical (batch, reporting) | < 24 hours | < 4 hours | Single-region, manual recovery acceptable |

**Assign tier before designing DR.** Tier determines which patterns below to apply.

---

## Cloud SQL High Availability

HA mode (`REGIONAL`) places a standby instance in a different zone. Failover is automatic (< 60s).
PITR provides a 7-day recovery window for point-in-time restores.

```hcl
resource "google_sql_database_instance" "primary" {
  database_version = "POSTGRES_16"
  region           = "us-central1"
  deletion_protection = true

  settings {
    tier              = "db-custom-2-7680"
    availability_type = "REGIONAL"  # HA — standby in different zone; ZONAL = no HA

    backup_configuration {
      enabled                        = true
      point_in_time_recovery_enabled = true  # PITR — 7-day window
      transaction_log_retention_days = 7
      start_time                     = "03:00"  # UTC — low traffic window

      backup_retention_settings {
        retained_backups = 30
        retention_unit   = "COUNT"
      }
    }

    insights_config {
      query_insights_enabled = true
    }
  }
}
```

**Note:** `REGIONAL` availability type doubles instance cost (primary + standby).
Only use for Critical and Standard tiers. Non-critical → `ZONAL`.

---

## PITR Recovery (Cloud SQL)

Use when data was corrupted or accidentally deleted. Creates a clone at a past point in time.

```bash
# Step 1 — Identify the target recovery time (before the incident)
# Format: RFC 3339 timestamp in UTC
RECOVERY_TIME="2026-03-14T10:30:00Z"

# Step 2 — Clone the instance to a recovery instance
gcloud sql instances clone SOURCE_INSTANCE RECOVERY_INSTANCE \
  --point-in-time="$RECOVERY_TIME"

# Step 3 — Validate data in the recovery instance
gcloud sql connect RECOVERY_INSTANCE --user=postgres

# Step 4 — If validated, update app connection string to point to recovery instance
# (Update Secret Manager secret or env var — do NOT hardcode connection strings)

# Step 5 — Keep the source instance. Deleting it also removes its automated backups.
# Decommissioning is a separate change that a person approves after the validation window,
# with a verified final backup or export. Never script it and never pass --quiet.
```

**Warning:** PITR clone is NOT the same as a promotion. The clone is a new instance — you must
redirect traffic manually. Test PITR quarterly; do not wait for an incident.

---

## Multi-Region Cloud Run

Deploy the same service to two regions behind one global load balancer. The load balancer sends each request to the
closest region, so both serve traffic (there is no idle standby): the data layer must accept calls from both.

```yaml
# .github/workflows/deploy-multi-region.yml
name: Deploy Multi-Region

on:
  push:
    branches: [main]

jobs:
  deploy:
    runs-on: ubuntu-latest
    permissions:
      id-token: write
      contents: read
    strategy:
      max-parallel: 1          # one region at a time; a failed deploy stops the second
      matrix:
        include:
          - region: us-central1
            min_instances: 1
          - region: us-east1
            min_instances: 1   # service health needs at least 1 instance per region

    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1

      - name: Authenticate to GCP
        uses: google-github-actions/auth@7c6bc770dae815cd3e89ee6cdf493a5fab2cc093 # v3.0.0
        with:
          workload_identity_provider: ${{ vars.WIF_PROVIDER }}
          service_account: ${{ vars.WIF_SERVICE_ACCOUNT }}

      - name: Deploy to ${{ matrix.region }}
        run: |
          gcloud run deploy ${{ vars.SERVICE_NAME }} \
            --region ${{ matrix.region }} \
            --image ${{ vars.IMAGE }} \
            --min-instances ${{ matrix.min_instances }} \
            --readiness-probe httpGet.path=/health
```

The new revision takes the region's traffic once it is ready. Do not add `--no-traffic` unless a later step runs
`gcloud run services update-traffic`; without it the release never serves.

---

## Global Load Balancer for Failover

Serverless NEGs do not support health checks, so a backend service over them takes no `health_checks`. Failover away
from a bad region comes from Cloud Run service health (the readiness probe above) and from outlier detection, which
reacts to real 5xx responses ([serverless NEG concepts](https://docs.cloud.google.com/load-balancing/docs/negs/serverless-neg-concepts)).

```hcl
resource "google_compute_backend_service" "api_backend" {
  name                  = "api-backend"
  load_balancing_scheme = "EXTERNAL_MANAGED"
  protocol              = "HTTPS"

  backend {
    group = google_compute_region_network_endpoint_group.primary.id # us-central1
  }

  backend {
    group = google_compute_region_network_endpoint_group.secondary.id # us-east1
  }

  outlier_detection {
    consecutive_errors           = 5
    enforcing_consecutive_errors = 100
    max_ejection_percent         = 50 # the default (10) is too low to eject one of two regions
    interval {
      seconds = 10
    }
    base_ejection_time {
      seconds = 30
    }
  }
}

resource "google_compute_region_network_endpoint_group" "primary" {
  name                  = "api-neg-primary"
  network_endpoint_type = "SERVERLESS"
  region                = "us-central1"

  cloud_run {
    service = var.service_name
  }
}

resource "google_compute_region_network_endpoint_group" "secondary" {
  name                  = "api-neg-secondary"
  network_endpoint_type = "SERVERLESS"
  region                = "us-east1"

  cloud_run {
    service = var.service_name
  }
}
```

---

## Firestore Multi-Region

Multi-region Firestore replicates data across two US regions with automatic failover.
**Choose location at creation — this cannot be changed after the database is created.**

```hcl
resource "google_firestore_database" "default" {
  project     = var.project_id
  name        = "(default)"
  location_id = "nam5"    # US multi-region (Iowa + South Carolina)
  type        = "FIRESTORE_NATIVE"

  # nam5 = multi-region (HA, ~2x cost of single region)
  # us-central1 = single-region (cheaper, no automatic geo-redundancy)
  # eur3 = Europe multi-region (Belgium + Netherlands)
}
```

**Cost:** Multi-region Firestore costs ~2x single-region. Use for Critical tier services only.

---

## DR Runbook Template

Customize per service. Store in `docs/runbooks/<service>-dr.md`.

```markdown
## Incident: [SERVICE] outage in [REGION]

### Declare Incident
- Incident commander: @[name]
- Notify: #[slack-channel], [pagerduty-policy]

### Assess Scope
1. Check Cloud Run: `gcloud run services list --region [PRIMARY_REGION]`
2. Check Cloud SQL: `gcloud sql instances describe [INSTANCE] --format='value(state)'`
3. Check Firestore: GCP Console → Firestore → Monitor tab
4. Check Global LB health: GCP Console → Load Balancing → Backend Services

### Cloud SQL Recovery
- If Cloud SQL is down and REGIONAL HA did not auto-failover:
  1. `gcloud sql instances failover [INSTANCE]` (triggers manual HA failover)
  2. If data loss suspected: initiate PITR clone (see gcp-resilience-dr.md)
  3. Update Secret Manager connection string if instance name changed

### Cloud Run Traffic Failover
- If primary region is unhealthy and Global LB has not auto-failed over:
  1. Confirm which region is failing (request logs by region; call each service URL)
  2. If manual failover is needed (production change, incident commander decides): remove that region's `backend`
     block in Terraform and apply

### Communicate
- Update status page within 15 minutes of incident start
- Notify stakeholders at RTO/2 mark if not resolved

### Post-Incident
- Root cause analysis within 48 hours
- Update this runbook with any gaps found
- Schedule PITR / failover drill if not tested in last 90 days
```

---

## DR Testing Schedule

| Test | Frequency | Procedure |
|------|-----------|-----------|
| PITR clone + data validation | Quarterly | Clone to test instance, verify row counts and recent data |
| Cloud Run second-region smoke test | Monthly | Call the us-east1 service URL, verify `/health` and one read path |
| Global LB failover drill | Semi-annually | In staging, remove the primary backend (or fail its readiness probe), confirm traffic shifts |
| Runbook walkthrough | Annually | Tabletop exercise with on-call team |
