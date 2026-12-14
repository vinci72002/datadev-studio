import { ApiOutlined, DatabaseOutlined, ReloadOutlined } from '@ant-design/icons'
import { Badge, Button, Card } from 'antd'
import { useEffect, useState } from 'react'

type HealthResult = 'healthy' | 'database-down' | 'api-down'

async function fetchHealth(signal: AbortSignal): Promise<HealthResult> {
  try {
    const response = await fetch('/api/health', { cache: 'no-store', signal })
    const health = await response.json()
    if (response.ok && health.status === 'ok' && health.database === 'reachable') {
      return 'healthy'
    }
    if (response.status === 503 && health.status === 'degraded' && health.database === 'unreachable') {
      return 'database-down'
    }
  } catch {
    return 'api-down'
  }
  return 'api-down'
}

export function HealthPanel() {
  const [request, setRequest] = useState(0)
  const [check, setCheck] = useState<{ result: HealthResult; checkedAt: Date } | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    void fetchHealth(AbortSignal.any([controller.signal, AbortSignal.timeout(7000)])).then((result) => {
      if (!controller.signal.aborted) {
        setCheck({ result, checkedAt: new Date() })
      }
    })
    return () => controller.abort()
  }, [request])

  const apiAvailable = check !== null && check.result !== 'api-down'
  const databaseAvailable = check?.result === 'healthy'

  return (
    <section className="health" aria-labelledby="health-heading">
      <div className="health-heading">
        <h2 id="health-heading">服务状态</h2>
        <Button
          icon={<ReloadOutlined />}
          loading={check === null}
          onClick={() => {
            setCheck(null)
            setRequest((value) => value + 1)
          }}
        >
          重新检查
        </Button>
      </div>
      <div className="health-grid" aria-live="polite" aria-busy={check === null}>
        <Card>
          <div className="health-card-heading"><ApiOutlined /><h3>后端 API</h3></div>
          <Badge
            status={check === null ? 'processing' : apiAvailable ? 'success' : 'error'}
            text={check === null ? '正在检查' : apiAvailable ? '连接正常' : '无法连接'}
          />
        </Card>
        <Card>
          <div className="health-card-heading"><DatabaseOutlined /><h3>PostgreSQL</h3></div>
          <Badge
            status={databaseAvailable ? 'success' : apiAvailable ? 'error' : 'default'}
            text={check === null ? '正在检查' : databaseAvailable ? '连接正常' : apiAvailable ? '无法连接' : '未能检查'}
          />
        </Card>
      </div>
      {check && (
        <p className="checked-at">
          上次检查 <time dateTime={check.checkedAt.toISOString()}>{check.checkedAt.toLocaleTimeString('zh-CN')}</time>
        </p>
      )}
    </section>
  )
}
