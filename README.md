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
* **Push to main** → validate → remap Genie catalog (`hr_dev` → `hr_prod`) → `bundle deploy --target prod` → run the job

## Genie agent (HR Attrition Insights)

The Genie agent ships with the bundle as a `genie_spaces` resource:

* `resources/hr_attrition_insights.genie_space.yml` — the resource (title, warehouse, parent path, permissions)
* `src/hr_attrition_insights.geniespace.json` — the serialized definition: tables, metadata, joins, SQL expressions, instructions, examples, starter questions, benchmarks

Flow:

* **Author in the DEV space** ("HR Attrition Insights", `hr_dev` catalog) in the Databricks UI.
* **Sync UI edits back to git** before merging — otherwise the next prod deploy overwrites them:

  `databricks bundle generate genie-space --existing-space-id 01f1ef5d29e310ae9792ea5ceb4a3ce0 --key hr_attrition_insights --force`

  Review the `src/hr_attrition_insights.geniespace.json` diff in the PR.
* **Push to main** deploys: the deploy job remaps `hr_dev.hr_practice` → `hr_prod.hr_practice` in the JSON (bundle variables are not interpolated inside `.geniespace.json`), then `bundle deploy --target prod` creates/updates the **prod space** ("HR Attrition Insights (prod)" under `/Workspace/Shared/hr_insights`).
* Never edit the prod space in the UI — changes belong in the dev space plus a PR.
* After a prod deploy, run the benchmark suite in the prod space to confirm answer quality.

## Local commands

```
databricks bundle validate --strict --target dev
databricks bundle validate --strict --target prod
databricks bundle deploy --target prod
databricks bundle generate genie-space --existing-space-id 01f1ef5d29e310ae9792ea5ceb4a3ce0 --key hr_attrition_insights --force
```
