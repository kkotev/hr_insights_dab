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

## Local commands

```
databricks bundle validate --strict --target dev
databricks bundle validate --strict --target prod
databricks bundle deploy --target prod
```
