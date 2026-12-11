from pydantic import BaseModel

from app.resources import Issue
from users import User


class ReportIssue(BaseModel):
    """Jira issue with its report tags for one user."""

    issue: Issue
    is_kpi: bool = False
    is_created: bool = False


class UserReport(BaseModel):
    """Collect unique report issues for one Jira user."""

    user: User
    issues: list[ReportIssue]
