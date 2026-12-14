import { Alert, Button, Card, Form, Input, Modal, Popconfirm, Select, Space, Table, Tag } from 'antd'
import { useEffect, useState } from 'react'
import { connectionsUrl, platformRequest } from './platformApi'
import type { Connection, Platform } from './platformApi'

type FormValues = Pick<Connection, 'platform' | 'name' | 'environment' | 'api_url'> &
  { auth?: Record<string, string> }

export function PlatformPage() {
  const [platforms, setPlatforms] = useState<Platform[]>([])
  const [connections, setConnections] = useState<Connection[]>([])
  const [editing, setEditing] = useState<Connection | 'new'>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [testResult, setTestResult] = useState<{ status: string; message: string }>()
  const [form] = Form.useForm<FormValues>()
  const platform = Form.useWatch('platform', form)

  useEffect(() => {
    void Promise.all([
      platformRequest<Platform[]>(connectionsUrl + '/catalog'), platformRequest<Connection[]>(connectionsUrl),
    ]).then(([directory, items]) => {
      setPlatforms(directory)
      setConnections(items)
    }).catch((failure: Error) => setError(failure.message))
  }, [])

  function edit(item: Connection | 'new') {
    form.resetFields()
    if (item !== 'new') form.setFieldsValue(item)
    setEditing(item)
    setError('')
    setTestResult(undefined)
  }

  async function save(values: FormValues) {
    setBusy(true)
    setError('')
    try {
      const auth = Object.fromEntries(Object.entries(values.auth ?? {}).filter(([, value]) => value?.trim()))
      const existing = editing !== 'new' && editing
      const saved = await platformRequest<Connection>(connectionsUrl + (existing ? `/${existing.id}` : ''),
        existing ? 'PUT' : 'POST', { ...values, auth: Object.keys(auth).length ? auth : undefined })
      setConnections((items) => [...items.filter((item) => item.id !== saved.id), saved])
      form.resetFields()
      setEditing(undefined)
    } catch (failure) {
      setError((failure as Error).message)
    } finally {
      setBusy(false)
    }
  }

  async function connectionAction(item: Connection, action: 'test' | 'delete' | 'clear') {
    setBusy(true)
    setTestResult(undefined)
    setError('')
    try {
      const url = connectionsUrl + `/${item.id}`
      if (action === 'test') {
        const result = await platformRequest<{ status: string; message: string }>(url + '/test', 'POST')
        setConnections((items) => items.map((connection) => connection.id === item.id
          ? { ...connection, status: result.status } : connection))
        setTestResult(result)
      } else if (action === 'delete') {
        await platformRequest(url, 'DELETE')
        setConnections((items) => items.filter((connection) => connection.id !== item.id))
      } else {
        const { name, platform, environment, api_url } = item
        const saved = await platformRequest<Connection>(url, 'PUT', { name, platform, environment, api_url, auth: {} })
        setConnections((items) => items.map((connection) => connection.id === item.id ? saved : connection))
        }
    } catch (failure) {
      setError((failure as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="analysis-panel">
      <div className="projects-heading"><h1>平台连接</h1><Button type="primary" disabled={!platforms.length} onClick={() => edit('new')}>新建连接</Button></div>
      {error && !editing && <Alert type="error" showIcon message={error} />}
      {testResult && <Alert showIcon message={testResult.message}
        type={testResult.status === 'connected' ? 'success' : testResult.status === 'failed' ? 'error' : 'info'} />}
      <Card title="已配置连接">
        <Table<Connection> rowKey="id" dataSource={connections} scroll={{ x: 860 }} pagination={false} columns={[
          { title: '连接名称', dataIndex: 'name' },
          { title: '平台类型', dataIndex: 'platform', render: (id: string) => platforms.find((item) => item.id === id)?.name ?? id },
          { title: '环境', dataIndex: 'environment' },
          { title: 'API 地址', dataIndex: 'api_url' },
          { title: '认证配置', render: (_, item) => item.credential_configured ? '已保存' : '未配置' },
          { title: '连接状态', render: (_, item) => {
            const latest = item.status
            if (latest === 'connected') return <Tag color="success">测试成功</Tag>
            if (latest === 'failed') return <Tag color="error">测试失败</Tag>
            if (latest === 'not_executed') return <Tag>未执行</Tag>
            return <Tag>{latest === 'untested' ? '未测试' : 'API 未接入'}</Tag>
          } },
          { title: '操作', render: (_, item) => <Space wrap>
            <Button size="small" disabled={busy} onClick={() => edit(item)}>编辑</Button>
            <Button size="small" disabled={busy} onClick={() => void connectionAction(item, 'test')}>测试连接</Button>
            {item.credential_configured && <Popconfirm title="清除保存的认证信息？" onConfirm={() => connectionAction(item, 'clear')}>
              <Button size="small" disabled={busy}>清除认证</Button>
            </Popconfirm>}
            <Popconfirm title="删除此连接？" onConfirm={() => connectionAction(item, 'delete')}>
              <Button danger size="small" disabled={busy}>删除</Button>
            </Popconfirm>
          </Space> },
        ]} />
      </Card>
      <Card title="平台目录">
        <Table<Platform> rowKey="id" dataSource={platforms} pagination={false} columns={[
          { title: '平台', dataIndex: 'name' },
          { title: '部署能力', render: (_, item) => Object.values(item.capabilities).map((value) => value.label).join('、') },
          { title: 'API 状态', render: (_, item) => item.api_ready ? '支持连接测试' : '待接入' },
        ]} />
      </Card>
      <Modal forceRender open={Boolean(editing)} title={editing === 'new' ? '新建连接' : '编辑连接'} confirmLoading={busy}
        onOk={() => form.submit()} onCancel={() => { if (!busy) { form.resetFields(); setEditing(undefined) } }}>
        {error && editing && <Alert type="error" showIcon message={error} />}
        <Form form={form} layout="vertical" onFinish={(values) => void save(values)} disabled={busy} autoComplete="off">
          <Form.Item name="platform" label="平台类型" rules={[{ required: true }]}>
            <Select options={platforms.map((item) => ({ label: item.name, value: item.id }))}
              onChange={() => form.setFieldValue('auth', undefined)} />
          </Form.Item>
          <Form.Item name="name" label="连接名称" rules={[{ required: true }]}><Input maxLength={120} /></Form.Item>
          <Form.Item name="environment" label="环境" rules={[{ required: true }]}><Input maxLength={80} placeholder="例如 开发、测试、生产" /></Form.Item>
          <Form.Item name="api_url" label="API 地址" rules={[{ required: true }]}><Input maxLength={500} placeholder="https://platform.example.com" /></Form.Item>
          {platforms.find((item) => item.id === platform)?.auth_fields.map((field) => (
            <Form.Item key={`${platform}:${field.key}`} name={['auth', field.key]} label={field.label} preserve={false}>
              {field.secret ? <Input.Password autoComplete="new-password" placeholder="留空保留已保存的凭证" /> : <Input />}
            </Form.Item>
          ))}
        </Form>
      </Modal>
    </div>
  )
}
