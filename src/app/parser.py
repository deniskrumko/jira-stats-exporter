import argparse
from pathlib import Path

from .resources import DEFAULT_TEAM_MARKER, CLICommands


def add_config_argument(
    parser: argparse.ArgumentParser,
    default: Path | str | None = None,
) -> None:
    """Add the shared config path option to an argument parser."""
    parser.add_argument(
        "--config",
        default=default,
        type=Path,
        help="Path to the Jira stats exporter TOML config",
    )


def add_json_argument(parser: argparse.ArgumentParser | argparse._MutuallyExclusiveGroup) -> None:
    """Add the shared option for plain JSON output."""
    parser.add_argument(
        "-j",
        "--json",
        action="store_true",
        help="Вывести результат в JSON без подсветки",
    )


def add_issue_output_arguments(parser: argparse.ArgumentParser) -> None:
    """Add Jira issue output options to a command parser."""
    add_json_argument(parser)
    parser.add_argument(
        "-d",
        "--description",
        action="store_true",
        help="Show Jira issue description",
    )


def add_user_argument(parser: argparse.ArgumentParser, role: str) -> None:
    """Add a Jira username option to a command parser."""
    parser.add_argument(
        "-u",
        "--user",
        default="me",
        help=f"Jira {role} username or 'me'",
    )


def add_team_argument(parser: argparse.ArgumentParser) -> None:
    """Add a configured team option to a command parser."""
    parser.add_argument(
        "-t",
        "--team",
        nargs="?",
        const=DEFAULT_TEAM_MARKER,
        help="Use configured team users, optionally by shortcut",
    )


def add_date_range_arguments(parser: argparse.ArgumentParser) -> None:
    """Add date range options to a command parser."""
    parser.add_argument(
        "-w",
        "--week",
        nargs="?",
        const=0,
        type=int,
        help="ISO week number or negative relative week (omit the value for the current week)",
    )
    parser.add_argument(
        "-q",
        "--quarter",
        nargs="?",
        const=0,
        type=int,
        help="Quarter number or negative relative quarter (omit the value for the current quarter)",
    )
    parser.add_argument(
        "-m",
        "--month",
        nargs="?",
        const=0,
        type=int,
        help="Month number or negative relative month (omit the value for the current month)",
    )
    parser.add_argument(
        "-d",
        "--day",
        nargs="?",
        const=0,
        type=int,
        help="Day of year or negative relative day (omit the value for today)",
    )
    parser.add_argument(
        "--from",
        dest="from_date",
        help="Range start date in YYYY-MM-DD",
    )
    parser.add_argument(
        "--to",
        dest="to_date",
        help="Range end date in YYYY-MM-DD",
    )
    parser.add_argument(
        "-y",
        "--year",
        type=int,
        help="Year for positive week, month, or day",
    )


def add_issue_list_output_arguments(
    parser: argparse.ArgumentParser, *, supports_json: bool = False
) -> None:
    """Add output options to an issue list command."""
    parser.add_argument(
        "--jql",
        action="store_true",
        help="Показать сгенерированный JQL-запрос",
    )

    formats: argparse.ArgumentParser | argparse._MutuallyExclusiveGroup = parser
    if supports_json:
        formats = parser.add_mutually_exclusive_group()
        add_json_argument(formats)
    formats.add_argument(
        "-s",
        "--stats-only",
        action="store_true",
        help="Показать только статистику по задачам",
    )


def build_parser() -> argparse.ArgumentParser:
    """Build and configure the command-line argument parser."""
    parser = argparse.ArgumentParser(
        prog="cli",
        description="Export statistics from Atlassian Jira",
    )
    add_config_argument(parser)
    subparsers = parser.add_subparsers(dest="command", required=True)

    config_parser = subparsers.add_parser(
        CLICommands.CONFIG,
        help="Show the config file or open it in VS Code",
    )
    add_config_argument(config_parser, argparse.SUPPRESS)
    config_subparsers = config_parser.add_subparsers(dest="config_action")
    add_config_argument(
        config_subparsers.add_parser("edit", help="Open the config file in VS Code"),
        argparse.SUPPRESS,
    )

    add_config_argument(
        subparsers.add_parser(
            CLICommands.ME,
            help="Show current Jira user",
        ),
        argparse.SUPPRESS,
    )

    issue_parser = subparsers.add_parser(
        CLICommands.ISSUE,
        help="Show Jira issue data",
    )
    add_config_argument(issue_parser, argparse.SUPPRESS)
    issue_parser.add_argument(
        "key",
        help="Ключ задачи Jira (например, ML-1234) или полная ссылка на неё",
    )
    add_issue_output_arguments(issue_parser)

    current_parser = subparsers.add_parser(
        CLICommands.CURRENT,
        aliases=["current"],
        help="Show Jira issue for the current Git branch",
    )
    current_parser.set_defaults(command=CLICommands.CURRENT)
    add_config_argument(current_parser, argparse.SUPPRESS)
    add_issue_output_arguments(current_parser)
    current_parser.add_argument(
        "-o",
        "--open",
        action="store_true",
        help="Open the Jira issue in a browser",
    )

    closed_parser = subparsers.add_parser(
        CLICommands.CLOSED,
        help="Show closed Jira issue links",
    )

    add_config_argument(closed_parser, argparse.SUPPRESS)
    add_user_argument(closed_parser, "responsible")
    add_team_argument(closed_parser)
    add_date_range_arguments(closed_parser)
    add_issue_list_output_arguments(closed_parser, supports_json=True)

    kpi_parser = subparsers.add_parser(
        CLICommands.KPI,
        help="Show KPI-tracked Jira issue links",
    )
    add_config_argument(kpi_parser, argparse.SUPPRESS)
    add_user_argument(kpi_parser, "responsible")
    add_team_argument(kpi_parser)
    add_date_range_arguments(kpi_parser)
    add_issue_list_output_arguments(kpi_parser)

    created_parser = subparsers.add_parser(
        CLICommands.CREATED,
        help="Show Jira issues created by a user",
    )
    add_config_argument(created_parser, argparse.SUPPRESS)
    add_user_argument(created_parser, "creator")
    add_team_argument(created_parser)
    add_date_range_arguments(created_parser)
    add_issue_list_output_arguments(created_parser, supports_json=True)

    in_progress_parser = subparsers.add_parser(
        CLICommands.IN_PROGRESS,
        help="Показать задачи Jira в работе",
    )
    add_config_argument(in_progress_parser, argparse.SUPPRESS)
    add_user_argument(in_progress_parser, "responsible")
    add_team_argument(in_progress_parser)
    add_issue_list_output_arguments(in_progress_parser, supports_json=True)

    report_parser = subparsers.add_parser(
        CLICommands.REPORT,
        help="Создать и открыть HTML-отчёт Jira",
    )
    add_config_argument(report_parser, argparse.SUPPRESS)
    add_user_argument(report_parser, "report user")
    add_team_argument(report_parser)
    add_date_range_arguments(report_parser)

    return parser
