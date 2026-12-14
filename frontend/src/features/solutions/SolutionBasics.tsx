import { Alert, Button, Card, Form, Input, Modal } from 'antd'
import { useState } from 'react'
import { SolutionTable } from './SolutionResults'
import { solutionRequest } from './solutionApi'
import type { DocumentUpdate, Engines, SolutionView } from './solutionApi'

const fields = [
  { key: 'project_name', label: '项目名称', limit: 120, required: true },
  { key: 'requirement_number', label: '需求单号', limit: 80 },
  { key: 'requirement_version', label: '需求版本', limit: 40 },
  { key: 'target_storage', label: '存储引擎', limit: 200, engine: true },
  { key: 'compute_engine', label: '计算引擎', limit: 200, engine: true },
  { key: 'scheduler', label: '调度引擎', limit: 200, engine: true },
  { key: 'developer_name', label: '大数据开发人员', limit: 120 },
  { key: 'reviewer_name', label: '技术评审人员', limit: 120 },
  { key: 'document_version', label: '文档版本', limit: 40, required: true },
] as const

type FormValues = Omit<DocumentUpdate, 'engines'> & Engines

const dateFormat = new Intl.DateTimeFormat('sv-SE', {
  timeZone: 'America/Guatemala', dateStyle: 'short', timeStyle: 'medium',
})

export function SolutionBasics({ id, document, disabled, onSaved }: {
  id: string
  document: SolutionView['document']
  disabled: boolean
  onSaved: (view: SolutionView, engines: Partial<Engines>) => void
}) {
  const [form] = Form.useForm<FormValues>()
  const [open, setOpen] = useState(false)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const values = { ...document, ...document.engines }
  const writtenAt = document.generated_at ? dateFormat.format(new Date(document.generated_at)) + ' UTC-0600' : '尚未生成'

  function edit() {
    form.setFieldsValue(Object.fromEntries(fields.map(({ key }) => [key, values[key]])))
    setError('')
    setOpen(true)
  }

  async function save({ target_storage, compute_engine, scheduler, ...delivery }: FormValues) {
    const engines: Partial<Engines> = {}
    const entered = { target_storage, compute_engine, scheduler }
    for (const key of Object.keys(entered) as (keyof Engines)[]) {
      const value = entered[key]?.trim() || null
      if (value !== document.engines[key]) engines[key] = value
    }
    setSaving(true)
    setError('')
    try {
      const latest = await solutionRequest(id, 'document', {
        project_name: delivery.project_name.trim(),
        requirement_number: delivery.requirement_number?.trim() || null,
        requirement_version: delivery.requirement_version?.trim() || null,
        developer_name: delivery.developer_name?.trim() || null,
        reviewer_name: delivery.reviewer_name?.trim() || null,
        document_version: delivery.document_version.trim(),
        engines,
      })
      onSaved(latest, engines)
      setOpen(false)
    } catch (failure) {
      setError((failure as Error).message)
    } finally {
      setSaving(false)
    }
  }

  return (
    <Card className="solution-basics" title="一、基本信息"
      extra={<Button disabled={disabled} onClick={edit}>编辑基本信息</Button>}>
      <SolutionTable label="基本信息" columns={['信息项', '内容']} rows={[
        ...fields.map((field) => [field.label, values[field.key] || ('engine' in field ? '未指定' : '未填写')]),
        ['编写时间', writtenAt],
      ]} />
      <Modal title="编辑基本信息" open={open} forceRender confirmLoading={saving}
        cancelButtonProps={{ disabled: saving }} closable={!saving} maskClosable={!saving} keyboard={!saving}
        okText="保存" cancelText="取消" onCancel={() => setOpen(false)} onOk={() => form.submit()}>
        {error && <Alert type="error" showIcon message={error} />}
        <Form form={form} layout="vertical" disabled={saving || disabled} onFinish={(input) => void save(input)}>
          {fields.map((field) => (
            <Form.Item key={field.key} name={field.key} label={field.label}
              rules={'required' in field ? [{ required: true, whitespace: true, message: `请输入${field.label}` }] : []}>
              <Input maxLength={field.limit} placeholder={'engine' in field ? '由 AI 推荐' : undefined} />
            </Form.Item>
          ))}
          <Form.Item label="编写时间"><Input readOnly value={writtenAt} /></Form.Item>
        </Form>
      </Modal>
    </Card>
  )
}
