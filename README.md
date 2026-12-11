# jira-stats-exporter

Export statistics from Atlassian Jira.

# Config

Application config is loaded from `--config` cli arg or `JIRA_STATS_EXPORTER_CONFIG` env var.

```toml
[api]
base_url = "https://jira.best-team.org"
api_token = "<your_api_token>"

[cli]
max_summary_length = 120

[jira]
allowed_labels = ["ml-docs", "ml-research", "ml-technical"]

[teams.backend]
name = "Backend team"
default = true
users = [
    "krumko",
]

[users.aliases]
bro = "solovyev"
sis = "cherednichenko"
gav = "baursak"
```

The `[jira]` section and `allowed_labels` are optional. When configured, labels outside
the list are highlighted in red in HTML reports. An empty list marks every label as
not allowed. Use `*` to match any sequence of characters, for example `aqa-*` matches
`aqa-allowed`.

# Basic usage

- `uv run cli <command>` - run a specific command

Pass `-w` (`--week`), `-q` (`--quarter`), `-m` (`--month`), or `-d` (`--day`)
without a number to select the current period, just as with an explicit `0`.

## Commands

- `config` - show the TOML config followed by its absolute file path
- `config edit` - open the config file in VS Code using the `code` command
- `me` - show response from `<jira_base_url>/rest/api/2/myself` to check if auth works
- `issue <issue_id>` - show details for a specific issue
- `closed --week` - show closed issues for the current week
- `closed --team backend --quarter -1` - show closed issues for past quarter for team backend
- `kpi --team backend --quarter -1` - show KPI-tracked issues for past quarter for team backend
- `created --user krumko --month` - show issues created by a user this month
- `created --team backend --quarter -1` - show issues created by team members last quarter
- `in-progress` - show Jira issues in progress for the current user
- `closed --week 0 --jql` - show closed issues and the generated JQL query
- `report --week 0` - create and open an HTML report for the current user
- `report --team --week 0` - create and open an HTML report for the default team
- `report --team backend --quarter -1` - create a report for a configured team

Pass `-j` (`--json`) to `in-progress`, `closed`, or `created` to write a JSON array
to stdout. Every issue has `key`, `summary`, `url`, and `status` fields. The status
is the Jira status name, or `null` if Jira did not return one. Team results use
the same array format, and an empty result is `[]`. Choose either `--json` or
`--stats-only`. With `--json --jql`, the JQL queries go to stderr.

```sh
uv run cli in-progress --json | jq -r '.[].key'
```
