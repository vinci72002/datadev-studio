import { Alert, Button, Card, Descriptions, Form, Input, Modal } from 'antd'
import { useState } from 'react'
import { projectError, saveProjectDelivery } from './projectsApi'
import type { Project, ProjectDelivery } from './projectsApi'

const deliveryFields = [
  { key: 'requirement_number', label: '需求单号', maxLength: 80, required: true },
  { key: 'requirement_version', label: '需求版本', maxLength: 40, required: false },
  { key: 'developer_name', label: '大数据开发人员', maxLength: 120, required: true },
  { key: 'reviewer_name', label: '技术评审人员', maxLength: 120, required: false },
  { key: 'document_version', label: '文档版本', maxLength: 40, required: true },
] as const

export function projectDeliveryItems(delivery: ProjectDelivery) {
  return deliveryFields.map(({ key, label }) => ({
    key, label, children: delivery[key] || '未填写',
  }))
}

export function ProjectDeliveryCard({ project, onSaved }: { project: Project; onSaved: (value: Project) => void }) {
  const [form] = Form.useForm<ProjectDelivery>()
  const [open, setOpen] = useState(false)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')

  function edit() {
    setError('')
    form.setFieldsValue(Object.fromEntries(deliveryFields.map(({ key }) => [key, project[key]])))
    setOpen(true)
  }

  async function save(values: ProjectDelivery) {
    setSaving(true)
    setError('')
    try {
      onSaved(await saveProjectDelivery(project.id, values))
      setOpen(false)
    } catch (failure) {
      setError(projectError(failure))
    } finally {
      setSaving(false)
    }
  }

  return (
    <Card title="项目交付信息" extra={<Button onClick={edit}>编辑交付信息</Button>}>
      <Descriptions column={{ xs: 1, sm: 2 }} items={projectDeliveryItems(project)} />
      <Modal title="编辑交付信息" open={open} forceRender confirmLoading={saving}
        cancelButtonProps={{ disabled: saving }} closable={!saving} maskClosable={!saving} keyboard={!saving}
        okText="保存交付信息" cancelText="取消" onCancel={() => setOpen(false)} onOk={() => form.submit()}>
        {error && <Alert type="error" showIcon message={error} />}
        <Form form={form} layout="vertical" disabled={saving} onFinish={(values) => void save(values)}>
          {deliveryFields.map(({ key, label, maxLength, required }) => (
            <Form.Item key={key} name={key} label={label}
              rules={required ? [{ required: true, whitespace: true, message: `请输入${label}` }] : []}>
              <Input maxLength={maxLength} placeholder={required ? undefined : '选填'} />
            </Form.Item>
          ))}
        </Form>
      </Modal>
    </Card>
  )
}
