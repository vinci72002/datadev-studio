PLATFORMS = {
    "bytebase": {
        "name": "Bytebase",
        "auth_fields": [
            {"key": "account", "label": "服务账号", "secret": False},
            {"key": "secret", "label": "服务账号密钥", "secret": True},
        ],
        "capabilities": {
            "database_change": {
                "label": "数据库变更",
                "parameters": [
                    {"key": "project", "label": "目标项目"},
                    {"key": "database", "label": "目标数据库"},
                ],
            },
        },
    },
    "dolphinscheduler": {
        "name": "DolphinScheduler",
        "auth_fields": [{"key": "token", "label": "访问 Token", "secret": True}],
        "capabilities": {
            "workflow_sql": {"label": "工作流 SQL 任务", "parameters": []},
            "workflow": {
                "label": "工作流",
                "parameters": [
                    {"key": "project", "label": "目标项目"},
                    {"key": "data_source", "label": "数据源"},
                ],
            },
            "compute": {"label": "计算脚本（供任务引用）", "parameters": []},
        },
    },
}
