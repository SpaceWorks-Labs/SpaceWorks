"""Staff routes of `analytics` that return money, personal details or a stored file (see the package)."""

ROWS = {
    "analytics.api.AnalyticsEmbedView.get": ("money | unit,window",
        'A link to a whole-space dashboard: a full browser session only (2474), and unit-limited staff are refused.'),
    "analytics.grafana_api.GrafanaBundleView.get": "person,file | permission",
    "analytics.grafana_api.GrafanaEmbedView.get": ("money | unit,window",
        'A link to a whole-space dashboard: unit-limited staff are refused, and names on it need the platform window.'),
    "analytics.grafana_api.GrafanaRenderView.get": ("money | unit,window",
        'An image of a whole-space dashboard: unit-limited staff are refused, and names on it need the platform window.'),
    "analytics.grafana_api.GrafanaTestView.post": ("money | unit",
        'Returns connection checks and a dashboard count. Space Manager not limited to a unit, or superadmin.'),
}
