import { Alert, Button, Card, Input, Select, Space, Tag } from 'antd'
import { useState } from 'react'
import { parseMetadata, saveMetadata, sourceError, uploadSource } from './sourcesApi'
import type { Dialect, DdlInput, SavedMetadata, TableMetadata } from './sourcesApi'
import { SourceUpload } from './SourceUpload'
import { useUnsavedSource } from './useUnsavedSource'

const emptyDdl: DdlInput = { text: '', filename: null, dialect: 'postgres' }

export function MetadataEditor({ id, saved }: { id: string; saved: SavedMetadata | null }) {
  const [draft, setDraft] = useState<DdlInput>(saved ?? emptyDdl)
  const [current, setCurrent] = useState(saved)
  const [tables, setTables] = useState<TableMetadata[]>(saved?.tables ?? [])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const original = current ?? emptyDdl
  const dirty = draft.text !== original.text || draft.filename !== original.filename || draft.dialect !== original.dialect
  useUnsavedSource(dirty)

  function change(next: DdlInput) {
    setDraft(next)
    setTables([])
    setError('')
  }

  async function run(action: 'preview' | 'save' | File) {
    setBusy(true)
    setError('')
    try {
      if (action === 'save') {
        const result = await saveMetadata(id, draft)
        setDraft(result)
        setCurrent(result)
        setTables(result.tables)
      } else {
        const preview = action === 'preview'
          ? await parseMetadata(id, draft)
          : await uploadSource(id, action, 'metadata', draft.dialect)
        setDraft(preview)
        setTables(preview.tables)
      }
    } catch (failure) {
      setError(sourceError(failure))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="source-panels">
      <Card title="数据库元数据" extra={
        <Space wrap>
          <SourceUpload accept=".sql,.ddl" disabled={busy} onFile={(file) => void run(file)} />
          <Button disabled={busy || !draft.text.trim()} onClick={() => void run('preview')}>解析预览</Button>
          <Button type="primary" disabled={busy || !draft.text.trim() || !dirty} onClick={() => void run('save')}>
            保存元数据
          </Button>
        </Space>
      }>
        <div className="source-settings">
          <label htmlFor="ddl-dialect">SQL 方言</label>
          <Select<Dialect>
            id="ddl-dialect"
            value={draft.dialect}
            disabled={busy}
            options={[{ value: 'postgres', label: 'PostgreSQL' }, { value: 'mysql', label: 'MySQL' }]}
            onChange={(dialect) => change({ ...draft, dialect })}
          />
          <span className="source-status" aria-live="polite">
            {dirty ? '有未保存的更改' : current ? `已保存 · ${new Date(current.updated_at).toLocaleString('zh-CN')}` : '尚未保存元数据'}
            {draft.filename && ` · ${draft.filename}`}
          </span>
        </div>
        {error && <Alert type="error" showIcon message={error} />}
        <Input.TextArea
          aria-label="SQL DDL"
          className="source-text source-sql"
          rows={11}
          value={draft.text}
          disabled={busy}
          maxLength={250000}
          placeholder="粘贴 CREATE TABLE 等建表语句，或上传 SQL / DDL 文件。"
          onChange={(event) => change({ ...draft, text: event.target.value })}
        />
        <p className="source-hint">解析会读取表和字段定义。保存会覆盖当前元数据。</p>
      </Card>
      {tables.length > 0 && (
        <Card title={dirty ? 'DDL 解析预览' : '已保存的表结构'}>
          {tables.map((table) => {
            const fullName = [table.database_name, table.schema_name, table.name].filter(Boolean).join('.')
            return (
              <section className="source-table" key={JSON.stringify([table.database_name, table.schema_name, table.name])}>
                <h3>{fullName}</h3>
                <div className="source-table-scroll">
                  <table aria-label={fullName}>
                    <thead><tr><th>字段</th><th>数据类型</th><th>主键</th><th>字段注释</th></tr></thead>
                    <tbody>
                      {table.columns.map((column) => (
                        <tr key={column.name}>
                          <td>{column.name}</td>
                          <td><code>{column.data_type}</code></td>
                          <td>{column.primary_key ? <Tag color="blue">主键</Tag> : '—'}</td>
                          <td>{column.comment ?? '—'}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </section>
            )
          })}
        </Card>
      )}
    </div>
  )
}
