# Terraform CI/CD — GitHub Actions

> GitHub Actions ONLY — never generate `cloudbuild.yaml` (workspace rule).

## Full Pipeline

```yaml
# .github/workflows/terraform.yml
name: Terraform

on:
  pull_request:
    paths: ['terraform/**']
  push:
    branches: [main]
    paths: ['terraform/**']

env:
  TF_VERSION: "~> 1.17.0"   # keep equal to required_version in versions.tf

jobs:
  validate:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
      - uses: hashicorp/setup-terraform@dfe3c3f87815947d99a8997f908cb6525fc44e9e # v4.0.1
        with:
          terraform_version: ${{ env.TF_VERSION }}
      - name: Format check
        run: terraform fmt -check -recursive terraform/
      - name: Validate modules
        run: |
          for dir in terraform/modules/*/; do
            echo "Validating $dir"
            terraform -chdir="$dir" init -backend=false
            terraform -chdir="$dir" validate
          done
      - name: tflint
        uses: terraform-linters/setup-tflint@6ffdbaa3be476b3431f7275c26966ef32ff60337 # v6.3.2
      - name: IaC misconfiguration scan (Trivy; tfsec's scanning moved into Trivy)
        uses: aquasecurity/trivy-action@ed142fd0673e97e23eac54620cfb913e5ce36c25 # v0.36.0
        with:
          scan-type: config
          scan-ref: terraform/
          hide-progress: true
          exit-code: '1'
          severity: CRITICAL,HIGH

  test:
    needs: validate
    runs-on: ubuntu-latest
    permissions:
      contents: read    # no id-token: tests use mock providers
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
      - uses: hashicorp/setup-terraform@dfe3c3f87815947d99a8997f908cb6525fc44e9e # v4.0.1
        with:
          terraform_version: ${{ env.TF_VERSION }}
      - name: Native terraform test (mock providers — no GCP auth required)
        run: |
          for dir in terraform/modules/*/; do
            echo "Testing $dir"
            terraform -chdir="$dir" init -backend=false
            terraform -chdir="$dir" test
          done

  plan:
    needs: test
    if: github.event_name == 'pull_request'
    runs-on: ubuntu-latest
    permissions:
      id-token: write
      contents: read
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
      - uses: google-github-actions/auth@7c6bc770dae815cd3e89ee6cdf493a5fab2cc093 # v3.0.0
        with:
          workload_identity_provider: ${{ vars.WIF_PROVIDER }}
          service_account: ${{ vars.TERRAFORM_PLAN_SA }}   # read-only, but it reads state: any secret stored in state is readable by PR code
          # Keep secrets out of state (ephemeral resources / write-only arguments), or run plan only for trusted branches.
      - uses: hashicorp/setup-terraform@dfe3c3f87815947d99a8997f908cb6525fc44e9e # v4.0.1
        with:
          terraform_version: ${{ env.TF_VERSION }}
      - name: Terraform Plan (staging)
        run: |
          cd terraform/environments/staging
          terraform init
          terraform plan -lock=false   # a read-only identity cannot write the state lock

  apply:
    needs: test       # not `plan`: that job is skipped on push, which would skip this one too
    if: github.event_name == 'push' && github.ref == 'refs/heads/main'
    runs-on: ubuntu-latest
    environment: staging
    concurrency: terraform-staging
    permissions:
      id-token: write
      contents: read
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
      - uses: google-github-actions/auth@7c6bc770dae815cd3e89ee6cdf493a5fab2cc093 # v3.0.0
        with:
          workload_identity_provider: ${{ vars.WIF_PROVIDER }}
          service_account: ${{ vars.TERRAFORM_APPLY_SA }}  # trusted only from environment:staging
      - uses: hashicorp/setup-terraform@dfe3c3f87815947d99a8997f908cb6525fc44e9e # v4.0.1
        with:
          terraform_version: ${{ env.TF_VERSION }}
      - name: Terraform Apply (staging)
        run: |
          cd terraform/environments/staging
          terraform init
          terraform plan -out=tfplan
          terraform apply tfplan
```

**Stage order enforced:** `validate -> test -> plan` on pull requests, `validate -> test -> apply` on `main`. Never skip test stage.

**Before the first run (apply changes real infrastructure):**
- Restrict the `staging` environment's deployment branches to `main`; the apply identity trusts that environment.
- Any environment that is production needs required reviewers on it.
- Create the two service accounts and bind them as in `terraform-module-library` › Workload Identity Federation
  (plan: read-only, repo-wide; apply: exact environment subject).
