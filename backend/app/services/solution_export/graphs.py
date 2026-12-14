from io import BytesIO

from PIL import Image, ImageDraw, ImageFont

from app.modules.solutions.schemas import ArchitectureNode, FlowGraph

FONT = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"


def graph_png(flow: FlowGraph) -> tuple[bytes, int, int]:
    width = 840
    node_width, node_height, row_height = 244, 49, 76
    remaining = [node.id for node in flow.nodes]
    coordinates: dict[str, tuple[int, int, int]] = {}
    row = 0
    while remaining:
        level = [node for node in remaining if not any(
            edge.target == node and edge.source in remaining for edge in flow.edges
        )]
        if not level:
            break
        for offset in range(0, len(level), 3):
            chunk = level[offset:offset + 3]
            for column, node in enumerate(chunk):
                x = int(width * (column + 0.5) / len(chunk))
                coordinates[node] = (x, 14 + row * row_height, row)
            row += 1
        remaining = [node for node in remaining if node not in level]

    height = 28 + max(row - 1, 0) * row_height + node_height
    image = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype(FONT, 23, index=2)
    technical_font = ImageFont.truetype(FONT, 16, index=2)
    for edge in flow.edges:
        if edge.source not in coordinates or edge.target not in coordinates:
            continue
        sx, sy, sr = coordinates[edge.source]
        tx, ty, tr = coordinates[edge.target]
        start_y = sy + node_height
        bend = start_y + 11
        points = (
            ((sx, start_y), (sx, bend), (tx, bend), (tx, ty - 4))
            if tr == sr + 1 else
            ((sx, start_y), (sx, bend), (width - 12, bend), (width - 12, ty - 11), (tx, ty - 11), (tx, ty - 4))
        )
        draw.line(points, fill="#5266b2", width=2)
        draw.polygon([(tx - 5, ty - 8), (tx + 5, ty - 8), (tx, ty - 1)], fill="#5266b2")
    for node in flow.nodes:
        if node.id not in coordinates:
            continue
        x, y, _ = coordinates[node.id]
        draw.rounded_rectangle(
            (x - node_width // 2, y, x + node_width // 2, y + node_height),
            radius=8, fill="#f1f4fc", outline="#b5c2ee", width=2,
        )
        label = " ".join(node.label.split())
        while draw.textlength(label, font=font) > node_width - 18:
            label = label[:-2] + "…"
        if isinstance(node, ArchitectureNode):
            draw.text((x, y + 14), label, anchor="mm", fill="#182847", font=font)
            name = node.technical_name
            name_width = int(draw.textlength(name, font=technical_font)) + 4
            line = Image.new("RGBA", (name_width, 21))
            ImageDraw.Draw(line).text((name_width // 2, 10), name, anchor="mm", fill="#5266b2", font=technical_font)
            if name_width > node_width - 18:
                line = line.resize((node_width - 18, line.height), Image.Resampling.LANCZOS)
            image.paste(line, (x - line.width // 2, y + 23), line)
        else:
            draw.text((x, y + node_height // 2), label, anchor="mm", fill="#182847", font=font)
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue(), width, height


def graph_connections(flow: FlowGraph) -> list[str]:
    labels = {node.id: node.label for node in flow.nodes}
    return [
        f"{labels[edge.source]} → {labels[edge.target]}" + (f"（{edge.label}）" if edge.label else "")
        for edge in flow.edges
    ]


def graph_markup(flow: FlowGraph) -> str:
    from html import escape

    def quote(label: str) -> str:
        return escape(label, quote=True).replace("`", "&#96;")

    # Renderer-local names avoid Mermaid reserved words in model-provided IDs.
    markers = {node.id: f"n{index}" for index, node in enumerate(flow.nodes)}
    rows = ["flowchart TD"]
    for node in flow.nodes:
        label = quote(" ".join(node.label.split()))
        if isinstance(node, ArchitectureNode):
            label += f"<br/>{quote(node.technical_name)}"
        rows.append(f'    {markers[node.id]}["{label}"]')
    rows += [
        f'    {markers[edge.source]} --> {markers[edge.target]}' for edge in flow.edges
    ]
    return "\n".join(rows)
