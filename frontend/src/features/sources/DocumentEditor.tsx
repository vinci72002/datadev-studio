import { Alert, Button, Card, Input, Space } from 'antd'
import { useState } from 'react'
import { saveDocument, sourceError, uploadSource } from './sourcesApi'
import type { SavedDocument, SourceText } from './sourcesApi'
import { SourceUpload } from './SourceUpload'
import { useUnsavedSource } from './useUnsavedSource'

export function DocumentEditor({ id, saved }: { id: string; saved: SavedDocument | null }) {
  const [draft, setDraft] = useState<SourceText>(saved ?? { text: '', filename: null })
  const [current, setCurrent] = useState(saved)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const dirty = draft.text !== (current?.text ?? '') || draft.filename !== (current?.filename ?? null)
  useUnsavedSource(dirty)

  async function importFile(file: File) {
    setBusy(true)
    setError('')
    try {
      setDraft(await uploadSource(id, file, 'document'))
    } catch (failure) {
      setError(sourceError(failure))
    } finally {
      setBusy(false)
    }
  }

  async function save() {
    setBusy(true)
    setError('')
    try {
      const result = await saveDocument(id, draft)
      setCurrent(result)
      setDraft(result)
    } catch (failure) {
      setError(sourceError(failure))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Card title="需求文档" extra={
      <Space wrap>
        <SourceUpload accept=".md,.markdown,.txt,.pdf,.docx" disabled={busy} onFile={(file) => void importFile(file)} />
        <Button type="primary" disabled={!draft.text.trim() || !dirty || busy} onClick={() => void save()}>
          保存文档
        </Button>
      </Space>
    }>
      <div className="source-status" aria-live="polite">
        {dirty ? '有未保存的更改' : current ? `已保存 · ${new Date(current.updated_at).toLocaleString('zh-CN')}` : '尚未保存文档'}
        {draft.filename && <span> · {draft.filename}</span>}
      </div>
      {error && <Alert type="error" showIcon message={error} />}
      <Input.TextArea
        aria-label="需求文档正文"
        className="source-text"
        rows={15}
        value={draft.text}
        disabled={busy}
        maxLength={250000}
        placeholder="输入需求正文，或上传 Markdown、TXT、PDF、DOCX 文件。"
        onChange={(event) => setDraft({ ...draft, text: event.target.value })}
      />
      <p className="source-hint">上传后可修改提取文字。保存会覆盖当前需求文档。</p>
    </Card>
  )
}
