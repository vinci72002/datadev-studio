"""Verified reference capabilities available to prompts and validators."""

DATABASE_REFERENCE = {
    "mysql": {"version": "8.4.13", "cte": True, "null_safe_equality": "<=>",
              "transactions": "InnoDB; DDL can commit implicitly",
              "amounts": "Use DECIMAL and round only at the specified stage."},
    "postgres": {"version": "17.12", "cte": True, "null_safe_equality": "IS NOT DISTINCT FROM",
                 "amounts": "Use NUMERIC and round only at the specified stage."},
}

DOLPHINSCHEDULER_CAPABILITIES = {
    "3.4.0": {
        "parameter_reference": "${name}",
        "sql_parameters": {
            "binding": "Use a bare ${name} as a JDBC value; never quote it, embed it in a string, "
                       "use :name or use text substitution !{name}. Cast a date binding as needed.",
            "localParams": {"prop": "parameter name", "direct": ["IN", "OUT"], "type": ["VARCHAR", "DATE", "INTEGER"],
                            "value": "configured value"},
            "sqlType": {"query": 0, "non_query": 1},
            "execution": "Query mode reads the first main statement. Workflow nodes do not share JDBC sessions.",
            "quality_alerts": "Make failed assertions fail the task; configure an existing DolphinScheduler alert group "
                              "for workflow failure. A result row containing FAIL does not fail a SQL task.",
            "schedule_alert_fields": {"warningType": "FAILURE", "warningGroupId": "existing alert group numeric ID"},
        },
        "supported_changes": {
            "task.timeoutFlag": {"enum": ["OPEN", "CLOSE"]},
            "task.timeout": {"type": "integer", "minimum": 0},
            "task.timeoutNotifyStrategy": {"enum": ["WARN", "FAILED", "WARNFAILED"]},
            "task.failRetryTimes": {"type": "integer", "minimum": 0},
            "task.failRetryInterval": {"type": "integer", "minimum": 0},
            "task.taskPriority": {"enum": ["HIGHEST", "HIGH", "MEDIUM", "LOW", "LOWEST"]},
        },
    },
}


def platform_reference(technology: dict, source_dialect: str) -> dict:
    engines = " ".join(str(value) for value in technology.values()).lower()
    databases = {}
    for name, rules in DATABASE_REFERENCE.items():
        if name in engines or (name == source_dialect and not any(engine in engines for engine in DATABASE_REFERENCE)):
            databases[name] = rules
    reference = {"scope": "Verified local reference versions; verify the deployment instance before assuming its version.",
                 "databases": databases}
    if not technology.get("scheduler") or "dolphinscheduler" in engines or "海豚" in engines:
        reference["dolphinscheduler"] = {"reference_version": "3.4.0", **DOLPHINSCHEDULER_CAPABILITIES["3.4.0"]}
    return reference
