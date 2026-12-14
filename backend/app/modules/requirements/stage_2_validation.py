from .context import SourceContext
from .stage_2_schema import Stage2Result, TargetField, TargetTable


def validate_specified(item: TargetTable | TargetField) -> None:
    if any(getattr(item, field) is None for field in item.specified) or (item.specified and not item.evidence):
        raise ValueError("需求明确规定的设计项必须包含值和原文依据。")


def retain_verified_evidence(context: SourceContext, item) -> None:
    verified = []
    for evidence in item.evidence:
        try:
            context.verify_excerpt(evidence, normalize_whitespace=True)
        except ValueError:
            continue
        verified.append(evidence)
    dropped = len(verified) != len(item.evidence)
    item.evidence = verified
    if isinstance(item, (TargetTable, TargetField)):
        if dropped:
            item.specified = []
        validate_specified(item)


def validate_stage_2(context: SourceContext, result: Stage2Result) -> None:
    targets = {table.name: table for table in result.target_data_models}
    mappings = {table.target_table: table for table in result.mapping_and_calculation.tables}
    if len(targets) != len(result.target_data_models) or len(mappings) != len(result.mapping_and_calculation.tables):
        raise ValueError("目标表名及其映射必须唯一。")
    if targets.keys() != mappings.keys():
        raise ValueError("每个目标表必须对应一组字段映射。")
    if not targets and not result.mapping_and_calculation.open_questions:
        raise ValueError("无法识别目标表时，请说明需要确认的问题。")

    for name, table in targets.items():
        retain_verified_evidence(context, table)
        fields = {field.name for field in table.fields}
        mapping = mappings[name]
        mapped = {field.target_field for field in mapping.field_mappings}
        if len(fields) != len(table.fields) or len(mapped) != len(mapping.field_mappings) or fields != mapped:
            raise ValueError(f"目标表 {name} 的每个目标字段必须有且仅有一条映射或待确认说明。")
        if table.unique_key and (
            len(set(table.unique_key)) != len(table.unique_key) or not set(table.unique_key) <= fields
        ):
            raise ValueError(f"目标表 {name} 的业务唯一键必须由已定义且不重复的目标字段组成。")

        for field in table.fields:
            retain_verified_evidence(context, field)
        for rule in mapping.table_rules:
            retain_verified_evidence(context, rule)

        for item in mapping.field_mappings:
            for source in item.source_fields:
                if not any(column.name == source.field for column in context.columns_for(source.table)):
                    raise ValueError("字段映射引用了元数据中不存在的源字段。")
            dependencies = set(item.target_dependencies)
            if not dependencies <= fields or item.target_field in dependencies:
                raise ValueError("派生计算必须引用同一目标表中已定义的其他目标字段。")
            if item.mapping_type != "DERIVED" and dependencies:
                raise ValueError("仅派生映射可依赖同一目标表的其他字段。")
            if item.mapping_type == "SYSTEM" and item.source_fields:
                raise ValueError("系统生成字段不应引用源字段。")
            if not item.open_question:
                if not item.mapping_type or not item.calculation:
                    raise ValueError("尚无法确定映射或计算逻辑的字段必须提供待确认说明。")
                if item.mapping_type in ("DIRECT", "LOOKUP", "AGGREGATE") and not item.source_fields:
                    raise ValueError("直接、关联和聚合映射必须列出源字段。")
                if item.mapping_type == "DERIVED" and not (item.source_fields or dependencies):
                    raise ValueError("派生映射必须列出源字段或依赖的其他目标字段。")
            retain_verified_evidence(context, item)
