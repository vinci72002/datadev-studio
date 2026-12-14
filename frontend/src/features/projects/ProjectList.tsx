import { PlusOutlined } from '@ant-design/icons'
import { Alert, Button, Form, Input, Modal, Popconfirm, Select, Space, Table, Tag } from 'antd'
import type { TableColumnsType } from 'antd'
import { useEffect, useState } from 'react'
import {
  deleteProject, listProjects, projectError, projectStatusLabels, saveProject,
} from './projectsApi'
import type { Project, ProjectValues } from './projectsApi'

const statusColors = { in_progress: 'blue', completed: 'green', archived: 'default' }
const emptyProject: ProjectValues = { name: '', description: '', status: 'in_progress' }

export function ProjectList() {
  const [projects, setProjects] = useState<Project[]>([])
  const [search, setSearch] = useState('')
  const [revision, setRevision] = useState(0)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [editor, setEditor] = useState<{ project?: Project } | null>(null)
  const [editorError, setEditorError] = useState('')
  const [saving, setSaving] = useState(false)
  const [deleting, setDeleting] = useState<string | null>(null)
  const [form] = Form.useForm<ProjectValues>()

  useEffect(() => {
    const controller = new AbortController()
    setLoading(true)
    setError('')
    void listProjects(search, controller.signal)
      .then(setProjects)
      .catch((failure: unknown) => {
        if (!controller.signal.aborted) setError(projectError(failure))
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false)
      })
    return () => controller.abort()
  }, [search, revision])

  function openEditor(project?: Project) {
    setEditorError('')
    form.setFieldsValue(project ?? emptyProject)
    setEditor({ project })
  }

  async function submit(values: ProjectValues) {
    setSaving(true)
    setEditorError('')
    try {
      await saveProject({
        name: values.name.trim(),
        description: values.description.trim(),
        status: values.status,
      }, editor?.project?.id)
      setEditor(null)
      setRevision((value) => value + 1)
    } catch (failure) {
      setEditorError(projectError(failure))
    } finally {
      setSaving(false)
    }
  }

  async function remove(project: Project) {
    setDeleting(project.id)
    setError('')
    try {
      await deleteProject(project.id)
      setRevision((value) => value + 1)
    } catch (failure) {
      setError(projectError(failure))
    } finally {
      setDeleting(null)
    }
  }

  const columns: TableColumnsType<Project> = [
    {
      title: '项目名称',
      dataIndex: 'name',
      render: (name: string, project) => <a href={`/projects/${project.id}`}>{name}</a>,
    },
    {
      title: '描述',
      dataIndex: 'description',
      ellipsis: true,
      render: (description: string) => description || '—',
    },
    {
      title: '状态',
      dataIndex: 'status',
      width: 110,
      render: (status: Project['status']) => <Tag color={statusColors[status]}>{projectStatusLabels[status]}</Tag>,
    },
    {
      title: '更新时间',
      dataIndex: 'updated_at',
      width: 170,
      render: (time: string) => new Date(time).toLocaleString('zh-CN'),
    },
    {
      title: '操作',
      width: 230,
      render: (_, project) => (
        <Space size="small">
          <Button type="link" size="small" href={`/projects/${project.id}`}>进入工作台</Button>
          <Button type="link" size="small" onClick={() => openEditor(project)}>编辑</Button>
          <Popconfirm
            title="删除项目？"
            description={`删除后，${project.name} 将从项目列表中移除。`}
            okText="确认删除"
            cancelText="取消"
            okButtonProps={{ danger: true }}
            onConfirm={() => remove(project)}
          >
            <Button type="link" size="small" danger loading={deleting === project.id} disabled={deleting !== null}>删除</Button>
          </Popconfirm>
        </Space>
      ),
    },
  ]

  return (
    <>
      <div className="projects-heading">
        <h1>项目管理</h1>
        <Button type="primary" icon={<PlusOutlined />} onClick={() => openEditor()}>创建项目</Button>
      </div>
      <Input.Search
        className="project-search"
        aria-label="搜索项目"
        placeholder="按项目名称或描述搜索"
        maxLength={120}
        allowClear
        enterButton="搜索"
        onSearch={(value) => setSearch(value.trim())}
      />
      {error && <Alert type="error" showIcon message={error} />}
      <Table
        className="project-table"
        rowKey="id"
        columns={columns}
        dataSource={projects}
        loading={loading}
        scroll={{ x: 820 }}
        pagination={{ pageSize: 10, showSizeChanger: false, hideOnSinglePage: true }}
        locale={{ emptyText: search ? '没有找到匹配的项目' : '暂无项目' }}
      />
      <Modal
        title={editor?.project ? '编辑项目' : '创建项目'}
        open={editor !== null}
        forceRender
        okText="保存"
        cancelText="取消"
        onOk={() => form.submit()}
        onCancel={() => setEditor(null)}
        confirmLoading={saving}
        closable={!saving}
        maskClosable={!saving}
        keyboard={!saving}
        cancelButtonProps={{ disabled: saving }}
      >
        {editorError && <Alert type="error" showIcon message={editorError} />}
        <Form form={form} layout="vertical" onFinish={(values) => void submit(values)} disabled={saving}>
          <Form.Item name="name" label="项目名称" rules={[
            { required: true, whitespace: true, message: '请输入项目名称' },
          ]}>
            <Input maxLength={120} />
          </Form.Item>
          <Form.Item name="description" label="项目描述">
            <Input.TextArea rows={4} maxLength={2000} showCount />
          </Form.Item>
          <Form.Item name="status" label="项目状态" rules={[{ required: true, message: '请选择状态' }]}>
            <Select options={Object.entries(projectStatusLabels).map(([value, label]) => ({ value, label }))} />
          </Form.Item>
        </Form>
      </Modal>
    </>
  )
}
