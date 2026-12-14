from io import BytesIO
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.main import app
from app.modules.sources.models import ProjectSources


def sample_pdf():
    content = b"BT /F1 12 Tf 30 100 Td (PDF requirements) Tj ET"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] /Resources "
        b"<< /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        f"<< /Length {len(content)} >>\nstream\n".encode() + content + b"\nendstream",
    ]
    pdf = b"%PDF-1.4\n"
    offsets = []
    for index, value in enumerate(objects, 1):
        offsets.append(len(pdf))
        pdf += f"{index} 0 obj\n".encode() + value + b"\nendobj\n"
    xref = len(pdf)
    pdf += b"xref\n0 6\n0000000000 65535 f \n"
    pdf += b"".join(f"{offset:010d} 00000 n \n".encode() for offset in offsets)
    return pdf + f"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()


def sample_docx():
    data = BytesIO()
    with ZipFile(data, "w") as archive:
        archive.writestr(
            "word/document.xml",
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            '<w:body><w:p><w:r><w:t>需求正文</w:t><w:tab/><w:t>明细</w:t></w:r></w:p></w:body>'
            '</w:document>',
        )
    return data.getvalue()


@pytest.fixture
def sources_client(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    ProjectSources.metadata.create_all(engine)
    monkeypatch.setenv("DB_PASSWORD", "test-password")
    monkeypatch.setattr("app.main.create_database_engine", lambda settings: engine)
    with TestClient(app) as client:
        project = client.post("/api/projects", json={"name": "需求验证"}).json()
        yield client, f"/api/projects/{project['id']}/sources", engine


@pytest.mark.parametrize(("filename", "file", "expected"), [
    ("requirements.md", b"\xef\xbb\xbf# Requirements", "# Requirements"),
    ("requirements.txt", "需求明细".encode(), "需求明细"),
    ("requirements.pdf", sample_pdf(), "PDF requirements"),
    ("requirements.docx", sample_docx(), "需求正文\t明细"),
])
def test_document_import_previews_without_saving(sources_client, filename, file, expected):
    client, url, _ = sources_client
    response = client.post(url + "/document/import", files={"file": (filename, file)})
    assert response.status_code == 200
    assert response.json() == {"text": expected, "filename": filename}
    assert client.get(url).json() == {"document": None, "metadata": None}


def test_latest_sources_are_independent_and_project_scoped(sources_client):
    client, url, engine = sources_client
    other = client.post("/api/projects", json={"name": "第二个项目"}).json()["id"]
    other_url = f"/api/projects/{other}/sources"
    ddl = """
    CREATE TABLE analytics.orders (tenant_id INT, id BIGINT, amount NUMERIC(10,2));
    ALTER TABLE ONLY analytics.orders ADD CONSTRAINT orders_pk PRIMARY KEY (tenant_id, id);
    COMMENT ON COLUMN analytics.orders.amount IS '订单金额';
    """
    first_document = {"text": "第一个项目的正文"}
    assert client.put(url + "/document", json=first_document).status_code == 200
    result = client.put(url + "/metadata", json={"text": ddl, "dialect": "postgres"})
    assert result.status_code == 200, result.text
    table = result.json()["tables"][0]
    assert table["name"] == "orders" and table["schema_name"] == "analytics"
    assert [column["primary_key"] for column in table["columns"]] == [True, True, False]
    assert table["columns"][2]["comment"] == "订单金额"
    assert "10" in table["columns"][2]["data_type"]

    assert client.put(other_url + "/document", json={"text": "另一份正文"}).status_code == 200
    assert client.get(other_url).json()["metadata"] is None
    assert client.get(url).json()["document"]["text"] == first_document["text"]
    assert client.put(url + "/document", json={"text": "覆盖正文"}).status_code == 200
    assert client.get(url).json()["metadata"]["tables"] == [table]

    mysql = "CREATE TABLE orders (id INT PRIMARY KEY, memo VARCHAR(80) COMMENT '备注');"
    preview = client.post(url + "/metadata/import", data={"dialect": "mysql"},
                          files={"file": ("orders.sql", mysql.encode())})
    assert preview.status_code == 200, preview.text
    assert preview.json()["tables"][0]["columns"][1]["comment"] == "备注"
    assert client.get(url).json()["metadata"]["dialect"] == "postgres"
    changed = client.put(url + "/metadata", json=preview.json())
    assert changed.status_code == 200
    assert client.get(url).json()["metadata"]["dialect"] == "mysql"
    assert client.get(url).json()["document"]["text"] == "覆盖正文"

    with Session(engine) as session:
        assert len(session.scalars(select(ProjectSources)).all()) == 2
    assert client.delete(url.removesuffix("/sources")).status_code == 204
    assert client.get(url).status_code == 404
    assert client.put(url + "/document", json=first_document).status_code == 404


def test_invalid_import_or_ddl_preserves_saved_data(sources_client):
    client, url, _ = sources_client
    assert client.post(url + "/document/import", files={"file": ("bad.docx", b"bad")}).status_code == 422
    assert client.post(url + "/document/import", files={"file": ("bad.pdf", b"bad")}).status_code == 422
    assert client.post(url + "/document/import", files={"file": ("script.exe", b"bytes")}).status_code == 415
    oversized = b"x" * (5 * 1024 * 1024 + 1)
    assert client.post(url + "/document/import", files={"file": ("oversized.txt", oversized)}).status_code == 413
    payload = {"text": "CREATE TABLE sample (id INT PRIMARY KEY);"}
    assert client.put(url + "/metadata", json=payload).status_code == 200
    for invalid in ("SELECT 1;", "CREATE TABLE sample (", "CREATE TABLE sample (id int, PRIMARY KEY (missing));"):
        assert client.put(url + "/metadata", json={"text": invalid}).status_code == 422
    assert client.get(url).json()["metadata"]["text"] == payload["text"]


def test_oceanbase_mysql_metadata_keeps_column_comments():
    from app.modules.sources.ddl import metadata_ddl, parse_ddl

    ddl = """CREATE TABLE t_fund_account (
      id bigint(20) NOT NULL COMMENT '账户Id',
      uid bigint(20) NOT NULL COMMENT '用户Id',
      asset_code int(11) NOT NULL COMMENT '资产唯一code',
      asset_symbol varchar(32) NOT NULL COMMENT '资产名称，如 USDT、ETH、EB',
      total_count decimal(32,18) NOT NULL DEFAULT '0.000000000000000000' COMMENT '总余额（available_count + frozen_count）',
      available_count decimal(32,18) NOT NULL DEFAULT '0.000000000000000000' COMMENT '可用余额',
      frozen_count decimal(32,18) NOT NULL DEFAULT '0.000000000000000000' COMMENT '冻结金额（待出账金额）',
      is_enabled tinyint(1) NOT NULL DEFAULT '1' COMMENT '账户是否启用：1启用，0停用',
      signature varchar(512) DEFAULT NULL COMMENT '防篡改加密串',
      created_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
      updated_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
      version bigint(20) NOT NULL DEFAULT '0' COMMENT '版本号',
      PRIMARY KEY (id),
      UNIQUE KEY idx_user_asset (uid, asset_code) BLOCK_SIZE 16384 LOCAL
    ) ORGANIZATION INDEX DEFAULT CHARSET = utf8mb4 ROW_FORMAT = DYNAMIC COMPRESSION = 'zstd_1.3.8' REPLICA_NUM = 2 BLOCK_SIZE = 16384 USE_BLOOM_FILTER = FALSE ENABLE_MACRO_BLOCK_BLOOM_FILTER = FALSE TABLET_SIZE = 134217728 PCTFREE = 0 COMMENT = '用户资金账户表'"""
    table, = parse_ddl(ddl, "mysql")
    assert table.name == "t_fund_account"
    assert len(table.columns) == 12
    assert [column.name for column in table.columns if column.primary_key] == ["id"]
    assert table.columns[4].data_type == "DECIMAL(32, 18)"
    assert table.columns[4].comment == "总余额（available_count + frozen_count）"
    normalized = metadata_ddl(ddl, "mysql")
    assert "UNIQUE KEY idx_user_asset (uid, asset_code)" in normalized
    assert "COMMENT = '用户资金账户表'" in normalized
