import { UploadOutlined } from '@ant-design/icons'
import { Button, Upload } from 'antd'

export function SourceUpload({
  accept, disabled, onFile,
}: {
  accept: string
  disabled: boolean
  onFile: (file: File) => void
}) {
  return (
    <Upload
      accept={accept}
      disabled={disabled}
      maxCount={1}
      showUploadList={false}
      beforeUpload={(file) => {
        onFile(file)
        return Upload.LIST_IGNORE
      }}
    >
      <Button icon={<UploadOutlined />} disabled={disabled}>上传文件</Button>
    </Upload>
  )
}
