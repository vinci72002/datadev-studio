import { Button, Input, Space, Tree } from 'antd'
import type { TreeDataNode } from 'antd'
import hljs from 'highlight.js/lib/common'
import scala from 'highlight.js/lib/languages/scala'
import 'highlight.js/styles/github.css'
import { useMemo } from 'react'
import type { CodeFile } from './codeApi'

hljs.registerLanguage('scala', scala)

function fileTree(files: CodeFile[]) {
  const root: TreeDataNode[] = []
  const directories = new Map<string, TreeDataNode[]>()
  for (const file of [...files].sort((a, b) => a.path.localeCompare(b.path))) {
    const parts = file.path.split('/')
    const filename = parts.pop()
    let children = root
    parts.forEach((part, index) => {
      const path = parts.slice(0, index + 1).join('/')
      let directory = directories.get(path)
      if (!directory) {
        directory = []
        directories.set(path, directory)
        children.push({ key: `dir:${path}`, title: part, children: directory, selectable: false })
      }
      children = directory
    })
    children.push({ key: file.path, title: filename, isLeaf: true })
  }
  return root
}

const flavors: Record<string, string> = {
  postgresql: 'sql', postgres: 'sql', mysql: 'sql', plpgsql: 'sql', pyspark: 'python', shell: 'bash', sh: 'bash',
}

function CodePreview({ file }: { file: CodeFile }) {
  const highlighted = useMemo(() => {
    const language = file.language.toLowerCase()
    const alias = flavors[language] ?? language
    return hljs.getLanguage(alias) ? hljs.highlight(file.content, { language: alias, ignoreIllegals: true }).value : null
  }, [file.content, file.language])
  return (
    <pre className="code-preview" tabIndex={0} aria-label="代码预览">
      {highlighted === null ? <code className="hljs">{file.content}</code>
        : <code className="hljs" dangerouslySetInnerHTML={{ __html: highlighted }} />}
    </pre>
  )
}

export function CodeFiles({ files, file, draft, locked, saving, download, onSelect, onEdit, onSave, onCopy }: {
  files: CodeFile[]
  file: CodeFile
  draft: string | null
  locked: boolean
  saving: boolean
  download?: string
  onSelect: (path: string) => void
  onEdit: (value: string | null) => void
  onSave: () => void
  onCopy: () => void
}) {
  const tree = useMemo(() => fileTree(files), [files])
  return (
    <div className="code-files">
      <nav className="code-file-tree" aria-label="生成文件树">
        <Tree.DirectoryTree defaultExpandAll treeData={tree} selectedKeys={[file.path]}
          onSelect={(keys) => { if (keys.length) onSelect(String(keys[0])) }} />
      </nav>
      <div className="code-file-content">
        <div className="code-file-heading"><strong>{file.path}</strong><span>{file.description}</span></div>
        <Space wrap>
          <Button onClick={onCopy}>复制代码</Button>
          <Button href={download} disabled={!download}>下载文件</Button>
          {draft === null
            ? <Button disabled={locked} onClick={() => onEdit(file.content)}>编辑</Button>
            : <>
              <Button type="primary" disabled={locked || draft === file.content || !draft.trim()}
                loading={saving} onClick={onSave}>保存文件</Button>
              <Button disabled={locked} onClick={() => onEdit(null)}>取消编辑</Button>
            </>}
        </Space>
        {draft === null ? <CodePreview file={file} />
          : <Input.TextArea className="code-editor" aria-label="编辑代码" spellCheck={false}
            rows={18} maxLength={200_000} disabled={locked} value={draft}
            onChange={(event) => onEdit(event.target.value)} />}
      </div>
    </div>
  )
}
