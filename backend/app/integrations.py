"""Connector registry — ALL systems named in the brief (Section 9).
Phase 1: every connector reports honest status (disconnected / not_configured).
connect() validates credentials are present and reports not_configured when
they are not; sync is NOT implemented and returns 501 — never a fake success.
"""
CONNECTORS = {
    "google_workspace": {"name": "Google Workspace", "scopes": ["drive.readonly", "gmail.readonly"]},
    "microsoft365": {"name": "Microsoft 365", "scopes": ["Files.Read", "Mail.Read"]},
    "slack": {"name": "Slack", "scopes": ["channels:read", "channels:history"]},
    "teams": {"name": "Microsoft Teams", "scopes": ["ChannelMessage.Read.All"]},
    "github": {"name": "GitHub", "scopes": ["repo:read"]},
    "gitlab": {"name": "GitLab", "scopes": ["read_api"]},
    "jira": {"name": "Jira", "scopes": ["read:jira-work"]},
    "linear": {"name": "Linear", "scopes": ["read"]},
    "notion": {"name": "Notion", "scopes": ["read"]},
    "salesforce": {"name": "Salesforce", "scopes": ["api", "refresh_token"]},
    "hubspot": {"name": "HubSpot", "scopes": ["crm.objects.contacts.read"]},
    "servicenow": {"name": "ServiceNow", "scopes": ["table:read"]},
    "postgres": {"name": "PostgreSQL", "scopes": ["database:read"]},
    "mysql": {"name": "MySQL", "scopes": ["database:read"]},
    "internal_api": {"name": "Internal company API", "scopes": ["custom"]},
}


def connector_status(provider: str) -> str:
    import os

    env_map = {
        "google_workspace": "GOOGLE_CLIENT_ID",
        "microsoft365": "MS_CLIENT_ID",
        "slack": "SLACK_BOT_TOKEN",
        "teams": "MS_CLIENT_ID",
        "github": "GITHUB_TOKEN",
        "gitlab": "GITLAB_TOKEN",
        "jira": "JIRA_TOKEN",
        "linear": "LINEAR_API_KEY",
        "notion": "NOTION_API_KEY",
        "salesforce": "SALESFORCE_CLIENT_ID",
        "hubspot": "HUBSPOT_TOKEN",
        "servicenow": "SERVICENOW_TOKEN",
        "postgres": "SOURCE_POSTGRES_URL",
        "mysql": "SOURCE_MYSQL_URL",
        "internal_api": "INTERNAL_API_TOKEN",
    }
    return "not_configured" if not os.getenv(env_map.get(provider, "")) else "disconnected"
