from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from app.app import App
from app.resources import TIME_METRICS, Issue
from core.date_ranges import DateRange
from jira import JQLClient, MockJiraAPIClient, MockJiraCustomFieldsClient
from reporter import HTMLReporter, MockReporterClient, ReportIssue, UserReport
from reporter.markup import render_jira_markup
from teams import MockTeamsClient
from users import MockUsersClient, User


def test_report_recognizes_an_issue_that_is_itself_an_epic(tmp_path: Path) -> None:
    """Avoid a missing-parent warning when Jira identifies the issue as an epic."""

    class EpicJiraClient(MockJiraAPIClient):
        """Return an epic with only the requested Jira fields."""

        def search(
            self,
            jql: str,
            fields: list[str] | None = None,
            start_at: int = 0,
            max_results: int = 50,
        ) -> dict[str, Any]:
            """Return an epic search result."""
            issue_fields = {"summary": "Epic summary", "issuetype": {"name": "Epic"}}
            return {
                "total": 1,
                "issues": [
                    {
                        "key": "ML-2304",
                        "fields": {
                            k: v for k, v in issue_fields.items() if fields is None or k in fields
                        },
                    }
                ],
            }

    app = App(
        api_client=EpicJiraClient(),
        cf_client=MockJiraCustomFieldsClient(),
        jql_client=JQLClient(),
        users_client=MockUsersClient({"me": User(username="krumko")}),
        teams_client=MockTeamsClient({}),
    )
    reporter = HTMLReporter(app.get_report_data, output_dir=tmp_path)
    date_range = DateRange(start=date(2026, 5, 1), end=date(2026, 5, 7))

    html = reporter.create_report(["me"], date_range).read_text(encoding="utf-8")

    assert "У задачи нет родительской задачи или связи с эпиком" not in html
    assert '<div class="epic">Эпик</div>' in html


def test_app_returns_complete_report_data(monkeypatch) -> None:
    """Merge overlapping Jira searches while keeping per-user tags and issue details."""
    api_client = MockJiraAPIClient()
    search_all = api_client.search_all

    def search_report_issues(jql: str, fields: list[str] | None = None) -> Iterator[dict[str, Any]]:
        """Return overlapping issues and distinct results for every report query."""
        for page in search_all(jql, fields=fields):
            shared, created_only = page["issues"]
            results = [
                [shared, {**shared, "key": "ML-3"}],
                [shared, {**shared, "key": "ML-4"}],
                [shared, {**shared, "key": "ML-5"}],
                [shared, created_only],
            ][len(api_client.search_calls) - 1]
            yield {"total": len(results), "issues": results}

    monkeypatch.setattr(api_client, "search_all", search_report_issues)
    app = App(
        api_client=api_client,
        cf_client=MockJiraCustomFieldsClient(),
        jql_client=JQLClient(),
        users_client=MockUsersClient({"me": User(username="krumko")}),
        teams_client=MockTeamsClient({}),
    )
    date_range = DateRange(start=date(2026, 5, 1), end=date(2026, 5, 31))

    progress_messages: list[str] = []
    report = app.get_report_data("me", date_range, progress_messages.append)

    assert report.user.username == "krumko"
    assert len(api_client.search_calls) == 4
    assert "resolution changed during" in api_client.search_calls[0]["jql"]
    assert "AND TTM > 1200" in api_client.search_calls[1]["jql"]
    assert "status changed during" in api_client.search_calls[1]["jql"]
    assert "status in" in api_client.search_calls[2]["jql"]
    assert 'created >= "2026-05-01"' in api_client.search_calls[3]["jql"]
    expected_fields = [
        "key",
        "summary",
        "description",
        "status",
        "labels",
        "assignee",
        "creator",
        "parent",
        "issuetype",
        "customfield_12606",
        "customfield_12602",
        "customfield_12603",
        "customfield_12604",
        "customfield_12605",
    ]
    assert all(call["fields"] == expected_fields for call in api_client.search_calls)
    assert [(item.issue.code, item.is_kpi, item.is_created) for item in report.issues] == [
        ("ML-1", True, True),
        ("ML-4", True, False),
        ("ML-5", False, False),
        ("ML-2", False, True),
        ("ML-3", False, False),
    ]
    issue = report.issues[0].issue
    assert issue.metrics == {
        "TTM": 3600,
        "Time in Progress": 1200,
        "Time in Review": 600,
        "Time in Resolved": 300,
    }
    assert issue.epic_name == "Platform epic"
    assert issue.epic_link == "ML-2161"
    assert issue.epic_url == "https://jira.example.test/browse/ML-2161"
    assert issue.labels == ["backend", "priority"]
    assert api_client.issue_calls == ["ML-2161"]
    assert progress_messages == [
        "krumko: Загрузка закрытых задач",
        "krumko: Загрузка задач KPI",
        "krumko: Загрузка задач в работе",
        "krumko: Загрузка созданных задач",
    ]


def test_html_reporter_writes_safe_complete_report(tmp_path: Path) -> None:
    """Write complete escaped HTML with readable issue metrics."""
    date_range = DateRange(start=date(2026, 5, 1), end=date(2026, 5, 7))
    issue = Issue(
        raw={
            "key": "ML-1",
            "fields": {
                "summary": "Fix <script>alert(1)</script>",
                "description": (
                    "Read https://example.com/docs?q=one&lang=ru.\n"
                    "Mirror www.example.org/path\n"
                    "!attachment.png|thumbnail!"
                ),
                "status": {"name": "In progress"},
                "labels": ["backend", "needs <review>"],
                "assignee": {"displayName": "John Doe"},
                "creator": {"displayName": "Jane Doe"},
            },
        },
        url="https://jira.example.test/browse/ML-1?source=a&view=b",
        metrics={
            "TTM": 90061,
            "Time in Progress": 3600,
            "Time in Review": None,
            "Time in Resolved": 0,
        },
        epic_link="ML-2161",
        epic_url="https://jira.example.test/browse/ML-2161",
        epic_name="Platform epic",
    )
    reports = {
        "me": UserReport(
            user=User(username="krumko"),
            issues=[ReportIssue(issue=issue, is_kpi=True, is_created=True)],
        ),
        "pupa": UserReport(user=User(username="pupa"), issues=[]),
    }
    progress_messages: list[str] = []
    reporter = HTMLReporter(
        lambda user, _date_range, _progress: reports[user],
        output_dir=tmp_path,
    )

    path = reporter.create_report(["me", "pupa"], date_range, progress_messages.append)

    assert path.parent == tmp_path
    assert path.name.startswith("jira_report_")
    assert path.suffix == ".html"
    html = path.read_text(encoding="utf-8")
    assert '<html lang="ru">' in html
    assert "Период: 2026-05-01 — 2026-05-07" in html
    assert "Fix &lt;script&gt;alert(1)&lt;/script&gt;" in html
    assert '<aside class="user-navigation">' in html
    assert 'href="#user-1">krumko</a>' in html
    assert html.count('href="#user-1-ML-1">ML-1</a>') == 1
    assert html.count('<article class="issue" id="user-1-ML-1">') == 1
    assert html.count('<ul class="issue-navigation">') == 1
    assert '<section id="user-1" class="user">' in html
    assert '<h2 class="user-title">krumko</h2>' in html
    assert 'href="#user-2">pupa</a>' in html
    assert 'target="_blank" rel="noopener noreferrer">ML-1</a>' in html
    assert "Исполнитель: John Doe / Автор: Jane Doe" in html
    assert '<span class="report-tag report-tag-kpi"><span aria-hidden="true">🏆</span> KPI' in html
    assert '<span class="report-tag"><span aria-hidden="true">🛠️</span> Создана' in html
    assert (
        '<span class="status status-in-progress"><span aria-hidden="true">🏃</span> В работе'
        in html
    )
    assert 'href="https://example.com/docs?q=one&amp;lang=ru" target="_blank"' in html
    assert 'href="https://www.example.org/path" target="_blank"' in html
    assert "📎 attachment.png" in html
    assert 'class="attachment"' in html
    assert "thumbnail!" not in html
    assert html.count('<details class="description-details">') == 1
    assert "<summary>Показать описание задачи</summary>" in html
    assert "<details open" not in html
    assert "Read <a href=" in html
    assert ">Platform epic</a>" in html
    assert 'href="https://jira.example.test/browse/ML-2161" target="_blank"' in html
    assert '<span class="label">backend</span>' in html
    assert '<span class="label">needs &lt;review&gt;</span>' in html
    assert "source=a&amp;view=b" in html
    assert "1 д 1 ч 1 мин" in html
    assert '<p class="empty">Нет задач</p>' in html
    assert "<span>TTM</span>" in html
    assert "<span>Время в работе</span>" in html
    assert "<span>Время на проверке</span>" in html
    assert "<span>Время в статусе «Решена»</span>" in html
    assert "Content-Security-Policy" in html
    assert "script-src 'none'" in html
    assert progress_messages == [
        "Сбор данных для me (1/2)",
        "Сбор данных для pupa (2/2)",
        "Формирование HTML",
        "Сохранение отчёта",
    ]


@pytest.mark.parametrize(
    ("jira_status", "variant", "icon", "label"),
    [
        ("В работе", "in-progress", "🏃", "В работе"),
        ("Закрыта", "closed", "✅", "Закрыта"),
        ("Resolved", "resolved", "⚠️", "Решена"),
        ("OPEN", "open", "📂", "Открытая"),
    ],
)
def test_html_reporter_shows_status_badge_for_shared_issue(
    tmp_path: Path, jira_status: str, variant: str, icon: str, label: str
) -> None:
    """Style Jira statuses and scope links to each user's copy of a shared issue."""
    date_range = DateRange(start=date(2026, 5, 1), end=date(2026, 5, 7))
    issue = Issue(raw={"key": "ML-1", "fields": {"status": {"name": jira_status}}})
    reporter = HTMLReporter(
        lambda user, _date_range, _progress: UserReport(
            user=User(username=user),
            issues=[ReportIssue(issue=issue)],
        ),
        output_dir=tmp_path,
    )

    html = reporter.create_report(["krumko", "pupa"], date_range).read_text(encoding="utf-8")

    assert html.count(f'class="status status-{variant}">') == 2
    assert html.count(f'<span aria-hidden="true">{icon}</span> {label}</span>') == 2
    assert '<span class="report-tag' not in html
    for target in ("user-1-ML-1", "user-2-ML-1"):
        assert html.count(f'href="#{target}">ML-1</a>') == 1
        assert html.count(f'<article class="issue" id="{target}">') == 1


def test_html_reporter_shows_missing_labels(tmp_path: Path) -> None:
    """Show a red missing-labels badge beside issue status."""
    date_range = DateRange(start=date(2026, 5, 1), end=date(2026, 5, 7))
    issue = Issue(raw={"key": "ML-1", "fields": {"labels": []}})
    report = UserReport(
        user=User(username="krumko"),
        issues=[ReportIssue(issue=issue)],
    )
    reporter = HTMLReporter(
        lambda _user, _date_range, _progress: report,
        output_dir=tmp_path,
    )

    html = reporter.create_report(["me"], date_range).read_text(encoding="utf-8")

    assert '<span class="no-labels">Нет меток</span>' in html
    assert (
        '<div class="epic no-epic">У задачи нет родительской задачи или связи с эпиком</div>'
        in html
    )
    assert '<div class="no-description">У задачи нет описания</div>' in html
    assert "<summary>Показать описание задачи</summary>" not in html
    assert '<div class="metrics">' not in html


def test_html_reporter_highlights_only_disallowed_labels(tmp_path: Path) -> None:
    """Highlight labels outside the configured list, including an empty list."""
    date_range = DateRange(start=date(2026, 5, 1), end=date(2026, 5, 7))
    issue = Issue(raw={"key": "ML-1", "fields": {"labels": ["ml-docs", "other"]}})
    report = UserReport(
        user=User(username="krumko"),
        issues=[ReportIssue(issue=issue)],
    )
    for allowed, expected in [
        (None, ('class="label">ml-docs', 'class="label">other')),
        (["ml-docs"], ('class="label">ml-docs', 'class="label invalid-label">other')),
        ([], ('class="label invalid-label">ml-docs', 'class="label invalid-label">other')),
    ]:
        reporter = HTMLReporter(
            lambda _user, _date_range, _progress: report,
            output_dir=tmp_path,
            allowed_labels=allowed,
        )
        html = reporter.create_report(["me"], date_range).read_text(encoding="utf-8")
        assert all(fragment in html for fragment in expected)


def test_html_reporter_matches_wildcards_against_whole_labels(tmp_path: Path) -> None:
    """Allow wildcard matches without accepting partial or case-insensitive matches."""
    date_range = DateRange(start=date(2026, 5, 1), end=date(2026, 5, 7))
    issue = Issue(
        raw={"key": "ML-1", "fields": {"labels": ["aqa", "aqa-allowed", "xaqa-test", "AQA-test"]}}
    )
    report = UserReport(
        user=User(username="krumko"),
        issues=[ReportIssue(issue=issue)],
    )
    reporter = HTMLReporter(
        lambda _user, _date_range, _progress: report,
        output_dir=tmp_path,
        allowed_labels=["aqa", "aqa-*"],
    )

    html = reporter.create_report(["me"], date_range).read_text(encoding="utf-8")

    assert '<span class="label">aqa</span>' in html
    assert '<span class="label">aqa-allowed</span>' in html
    assert '<span class="label invalid-label">xaqa-test</span>' in html
    assert '<span class="label invalid-label">AQA-test</span>' in html


def test_html_reporter_shows_zero_metric_and_hides_all_empty_metrics(
    tmp_path: Path,
) -> None:
    """Show zero as a metric and hide metrics when every value is missing."""
    date_range = DateRange(start=date(2026, 5, 1), end=date(2026, 5, 7))
    issue_with_zero = Issue(
        raw={"key": "ML-1", "fields": {}},
        metrics={"TTM": 0, "Time in Progress": None},
    )
    issue_without_metrics = Issue(
        raw={"key": "ML-2", "fields": {}},
        metrics={metric: None for metric in TIME_METRICS},
    )
    report = UserReport(
        user=User(username="krumko"),
        issues=[ReportIssue(issue=issue_with_zero), ReportIssue(issue=issue_without_metrics)],
    )
    reporter = HTMLReporter(
        lambda _user, _date_range, _progress: report,
        output_dir=tmp_path,
    )

    html = reporter.create_report(["me"], date_range).read_text(encoding="utf-8")
    first_issue_html = html.split('<article class="issue" id="user-1-ML-1">', 1)[1].split(
        "</article>", 1
    )[0]
    second_issue_html = html.split('<article class="issue" id="user-1-ML-2">', 1)[1].split(
        "</article>", 1
    )[0]

    assert '<div class="metrics">' in first_issue_html
    assert "0 мин" in first_issue_html
    assert '<div class="metrics">' not in second_issue_html


def test_html_reporter_shows_parent_task_before_epic(tmp_path: Path) -> None:
    """Show a linked parent task instead of an epic."""
    date_range = DateRange(start=date(2026, 5, 1), end=date(2026, 5, 7))
    issue = Issue(
        raw={"key": "ML-1", "fields": {}},
        parent_link="ML-2165",
        parent_url="https://jira.example.test/browse/ML-2165",
        parent_name="Prepare the Airflow 3 test environment",
        epic_name="Platform epic",
        epic_url="https://jira.example.test/browse/ML-2161",
    )
    report = UserReport(
        user=User(username="krumko"),
        issues=[ReportIssue(issue=issue)],
    )
    reporter = HTMLReporter(
        lambda _user, _date_range, _progress: report,
        output_dir=tmp_path,
    )

    html = reporter.create_report(["me"], date_range).read_text(encoding="utf-8")

    assert 'Родительская задача: <a href="https://jira.example.test/browse/ML-2165"' in html
    assert ">Prepare the Airflow 3 test environment</a>" in html
    assert ">Platform epic</a>" not in html


def test_jira_markup_renders_rich_description() -> None:
    """Render Jira headings, effects, lists, tables, code, and attachments."""
    description = """*Контекст*

Ранее оказалось {*}недостаточно{*}.

*Что нужно сделать*
# *Проверить и почистить данные*
** Склеить файл ({{{}Ver_result_kolesa.xlsx{}}})
** Проверить даты
# *Оценить качество*
** Посчитать статистическую связь

||Признак||Качество||
|score|высокое|

{noformat}
raw *text*
{noformat}

[^Анализ.ipynb]
!chart.png|thumbnail!

h3. *{color:#FF0000}Выводы{color}*
"""

    html = render_jira_markup(
        description,
        "https://jira.example.test/browse/ML-1?source=report&view=full",
    )

    assert "<strong>Контекст</strong>" in html
    assert "<strong>недостаточно</strong>" in html
    assert "<ol>" in html
    assert "<ul>" in html
    assert "<li>Склеить файл" in html
    assert "<code>Ver_result_kolesa.xlsx</code>" in html
    assert "<table>" in html
    assert "<pre><code>raw *text*" in html
    assert '<h3><strong><font color="#FF0000">Выводы</font></strong></h3>' in html
    assert "📎 Анализ.ipynb" in html
    assert "📎 chart.png" in html
    assert html.count('class="attachment"') == 2
    assert 'href="https://jira.example.test/browse/ML-1?source=report&amp;view=full"' in html
    assert "<img" not in html


def test_jira_markup_sanitizes_xss_payloads() -> None:
    """Remove executable HTML, dangerous attributes, and unsafe URL schemes."""
    description = """Safe text
<script>alert(1)</script>
<style>body { display: none }</style>
<iframe src="https://evil.example"></iframe>
<img src="x" onerror="alert(2)">
<a href="javascript:alert(3)" onclick="alert(4)">bad link</a>
<a href="data:text/html,evil">data link</a>
<a href="https://safe.example" title="Safe" onclick="alert(5)">safe link</a>
"""

    html = render_jira_markup(description)

    assert "Safe text" in html
    assert "alert(" not in html
    assert "display: none" not in html
    assert "<script" not in html
    assert "<style" not in html
    assert "<iframe" not in html
    assert "<img" not in html
    assert "javascript:" not in html
    assert "data:text" not in html
    assert "onclick" not in html
    assert '<a target="_blank" rel="noopener noreferrer">bad link</a>' in html
    assert 'href="https://safe.example"' in html
    assert 'target="_blank" rel="noopener noreferrer"' in html


def test_mock_reporter_records_calls(tmp_path: Path) -> None:
    """Record mock report users and date range."""
    path = tmp_path / "report.html"
    reporter = MockReporterClient(path)
    date_range = DateRange(start=date(2026, 5, 1), end=date(2026, 5, 7))

    result = reporter.create_report(["krumko", "pupa"], date_range)

    assert result == path
    assert reporter.calls == [(["krumko", "pupa"], date_range)]
