# HR Insights — Production Bundle

End-to-end HR attrition analytics with governance, deployed by CI/CD.

## What deploys

One job (`hr_insights_build`) with two tasks per environment:

1. **build** — bronze → silver → gold star schema (constraints included) from the parameterized build notebook. The first PROD run creates `hr_prod` and its schema (never done by hand).
2. **governance_apply** — column tags, mask/row-filter functions, ABAC policies, and the `mv_employees` metric view. Same idempotent DDL as dev.

## Environments

| Target | Catalog | Schema | Mode | Created by |
| --- | --- | --- | --- | --- |
| dev | `hr_dev` | `hr_practice` | development | hands-on iteration |
| prod | `hr_prod` | `hr_practice` | production | this bundle only |

Governed tags (`class.compensation`, `region_scope`) and groups (`hr_salary`, `hr_emea`) live at the account level and are shared across environments.

## Pipeline (GitHub Actions)

* **PR to main** → `bundle validate --strict` on dev + prod targets (merge blocked on failure)
* **Push to main** → validate → `bundle deploy --target prod` → run the job

## Pipeline (GitHub Actions)

* **PR to main** → `bundle validate --strict` on dev + prod targets (merge blocked on failure) + **Genie drift check**: `genie/deploy_genie.py --check` fails if the live dev space's metadata drifted from `genie/hr_attrition_insights.space.yml`
* **Push to main** → validate → `bundle deploy --target prod` → run the job → **sync dev Genie space** → **deploy prod Genie space**

## Genie agent (HR Attrition Insights)

The Genie agent is version-controlled alongside the data:

* `genie/hr_attrition_insights.space.yml` — the **source of truth**: tables, metadata, joins, SQL expressions, instructions, examples, starter questions, benchmarks. All changes go through PR.
* `genie/deploy_genie.py` — deploys the definition: `--apply-dev` syncs the dev space; `--apply-prod` creates/updates the **prod space** (named "HR Attrition Insights (prod)"), rewriting `hr_dev.*` → `hr_prod.*`.
* Two spaces, one per environment — mirroring the dev/prod catalog split. Never edit the prod space in the UI; change the YAML and merge.
* Guarded deploy: the Genie Spaces REST sub-resource endpoints evolve; the script reports any endpoint it cannot use as `[skip]` with the HTTP error instead of failing. Read the deploy log's `[skip]` lines — the first runs double as contract verification.
* After a prod deploy, run the benchmark suite in the prod space to confirm answer quality (benchmarks ship with the definition).

## Local commands

```
databricks bundle validate --strict --target dev
databricks bundle validate --strict --target prod
databricks bundle deploy --target prod
```
