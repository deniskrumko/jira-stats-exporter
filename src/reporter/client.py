import re
from abc import ABC, abstractmethod
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape

from core.date_ranges import DateRange

from .markup import render_jira_markup
from .resources import UserReport

type ReportProgress = Callable[[str], None]
type ReportDataLoader = Callable[[str, DateRange, ReportProgress | None], UserReport]

COMPONENTS_DIR = Path(__file__).parent / "components"

METRIC_LABELS = {
    "TTM": "TTM",
    "Time in Progress": "Время в работе",
    "Time in Review": "Время на проверке",
    "Time in Resolved": "Время в статусе «Решена»",
}

STATUS_BADGES = {
    "in progress": ("in-progress", "🏃", "В работе"),
    "closed": ("closed", "✅", "Закрыта"),
    "resolved": ("resolved", "⚠️", "Решена"),
    "open": ("open", "📂", "Открытая"),
}
STATUS_BADGES.update(
    {label.casefold(): (variant, icon, label) for variant, icon, label in STATUS_BADGES.values()}
)
STATUS_BADGES["открыта"] = STATUS_BADGES["open"]


def _create_template_environment() -> Environment:
    """Create the HTML component template environment."""
    return Environment(
        loader=FileSystemLoader(COMPONENTS_DIR),
        autoescape=select_autoescape(enabled_extensions=("html",), default_for_string=True),
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
    )


class ABCReporterClient(ABC):
    """Define the report generation client interface."""

    @abstractmethod
    def create_report(
        self,
        users: list[str],
        date_range: DateRange,
        progress: ReportProgress | None = None,
    ) -> Path:
        """Create a report for Jira users and a date range."""


class HTMLReporter(ABCReporterClient):
    """Generate self-contained HTML reports from Jira issue data."""

    def __init__(
        self,
        data_loader: ReportDataLoader,
        output_dir: Path = Path("/tmp/jira_stats_exporter/reports"),
        allowed_labels: list[str] | None = None,
    ) -> None:
        """Initialize class instance."""
        self._data_loader = data_loader
        self._output_dir = output_dir
        self._allowed_labels = (
            [re.compile(re.escape(label).replace(r"\*", ".*")) for label in allowed_labels]
            if allowed_labels is not None
            else None
        )
        self._template = _create_template_environment().get_template("report.html")

    def create_report(
        self,
        users: list[str],
        date_range: DateRange,
        progress: ReportProgress | None = None,
    ) -> Path:
        """Create an HTML report for Jira users and a date range."""
        created_at = datetime.now().astimezone()
        reports = []
        for index, user in enumerate(users, start=1):
            self._notify(progress, f"Сбор данных для {user} ({index}/{len(users)})")
            reports.append(self._data_loader(user, date_range, progress))

        self._notify(progress, "Формирование HTML")
        html = self._render(reports, date_range, created_at)
        self._notify(progress, "Сохранение отчёта")
        self._output_dir.mkdir(parents=True, exist_ok=True)
        path = self._output_dir / f"jira_report_{created_at:%Y%m%d_%H%M%S_%f}.html"
        path.write_text(html, encoding="utf-8")
        return path

    @staticmethod
    def _notify(progress: ReportProgress | None, message: str) -> None:
        """Send a report progress message when a callback is configured."""
        if progress is not None:
            progress(message)

    def _render(
        self,
        reports: list[UserReport],
        date_range: DateRange,
        created_at: datetime,
    ) -> str:
        """Render a complete HTML report document."""
        return self._template.render(
            reports=reports,
            is_label_allowed=self._is_label_allowed,
            date_range=date_range,
            created_at=created_at,
            metric_labels=METRIC_LABELS,
            status_badges=STATUS_BADGES,
            format_duration=self._format_duration,
            render_jira_markup=render_jira_markup,
        )

    def _is_label_allowed(self, label: str) -> bool:
        """Check whether a label matches an allowed pattern."""
        return self._allowed_labels is None or any(
            pattern.fullmatch(label) for pattern in self._allowed_labels
        )

    @staticmethod
    def _format_duration(seconds: int) -> str:
        """Format seconds as days, hours, and minutes."""
        days, remainder = divmod(seconds, 24 * 60 * 60)
        hours, remainder = divmod(remainder, 60 * 60)
        minutes = remainder // 60
        parts = []
        if days:
            parts.append(f"{days} д")
        if hours:
            parts.append(f"{hours} ч")
        if minutes or not parts:
            parts.append(f"{minutes} мин")
        return " ".join(parts)
