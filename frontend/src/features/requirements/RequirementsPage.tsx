import { Alert, Button, Spin, Tag } from 'antd'
import { useState } from 'react'
import { Stage1Results } from './Stage1Results'
import { Stage2Results } from './Stage2Results'
import { Stage3Results } from './Stage3Results'
import { Stage4Results } from './Stage4Results'
import { useStageAnalysis } from './useStageAnalysis'

const stages = ['基础需求分析', '核心业务建模', '处理与质量分析', '风险分析']
const runLabels = { running: '分析中', succeeded: '分析成功', failed: '分析失败' }

export function RequirementsPage({ id }: { id: string }) {
  const [stage, setStage] = useState(0)
  const first = useStageAnalysis(id, 1)
  const second = useStageAnalysis(id, 2,
    `${first.view?.run?.started_at ?? ''}/${first.view?.run?.status ?? ''}/${first.view?.stale ?? ''}`,
  )
  const third = useStageAnalysis(id, 3,
    `${first.view?.run?.started_at ?? ''}/${first.view?.run?.status ?? ''}/${second.view?.run?.started_at ?? ''}/${second.view?.run?.status ?? ''}/${second.view?.stale ?? ''}`,
  )
  const fourth = useStageAnalysis(id, 4,
    `${third.view?.run?.started_at ?? ''}/${third.view?.run?.status ?? ''}/${third.view?.stage_1_ready ?? ''}/${third.view?.stage_2_ready ?? ''}/${third.view?.stale ?? ''}`,
  )
  const analyses = [first, second, third, fourth]
  const active = analyses[stage]
  const { view, running, busy, error } = active
  const runStatus = view?.run?.status
  const stage1Ready = !first.running && Boolean(
    first.view?.result && !first.view.stale && first.view.run?.status === 'succeeded' && second.view?.stage_1_ready,
  )
  const stage2Ready = stage1Ready && !second.running && Boolean(
    second.view?.result && !second.view.stale && second.view.run?.status === 'succeeded' && third.view?.stage_2_ready,
  )
  const stage3Ready = stage2Ready && !third.running && Boolean(
    third.view?.result && !third.view.stale && third.view.run?.status === 'succeeded' && fourth.view?.stage_3_ready,
  )
  const prerequisites = [true, stage1Ready, stage2Ready, stage3Ready]
  const prerequisitesMessages = [
    '', '请先完成有效的 Stage 1 分析。', '请先完成有效的 Stage 1 和 Stage 2 分析。',
    '请先完成有效的 Stage 1、Stage 2 和 Stage 3 分析。',
  ]
  const stale = view?.stale || (stage < 3 && Boolean(view?.result && !prerequisites[stage]))

  return (
    <>
      <h1>AI 分析</h1>
      <div className="analysis-stages" aria-label="分析阶段">
        {stages.map((title, index) => {
          const analysis = analyses[index]
          const ready = analysis.view?.configured && analysis.view.has_document && analysis.view.has_metadata
            && prerequisites[index]
          return (
            <div className="analysis-stage" key={title} data-active={stage === index}>
              <button
                className="analysis-stage-selector"
                type="button"
                onClick={() => setStage(index)}
                aria-pressed={stage === index}
              >
                <small>Stage {index + 1}</small>{title}
              </button>
              <Button type="primary" size="small" disabled={stage !== index || !ready || analysis.running} loading={stage === index && analysis.running}
                title={!prerequisites[index] ? prerequisitesMessages[index] : undefined}
                onClick={() => void analysis.analyze()}>
                {analysis.view?.result ? '重新分析' : '开始分析'}
              </Button>
            </div>
          )
        })}
      </div>
      <div className="analysis-panel">
        {error && <Alert type="error" showIcon message={error} />}
        {!view && !error && <Spin aria-label="正在加载分析" />}
        {view && !view.configured && <Alert showIcon type="info" message="配置 DeepSeek API Key 后可运行分析。" />}
        {view && (!view.has_document || !view.has_metadata) && (
          <Alert showIcon type="info" message={
            <span>请先保存<a href={`/projects/${id}/sources/document`}>需求文档</a>和<a href={`/projects/${id}/sources/metadata`}>数据库元数据</a>。</span>
          } />
        )}
        {view && !prerequisites[stage] && (
          <Alert showIcon type="info" message={prerequisitesMessages[stage]} />
        )}
        {!running && stale && <Alert type="warning" showIcon message={
          stage === 0 || stage === 3 ? '资料已更新，当前分析结果已失效。请重新分析。'
            : `输入资料或前序分析已更新，当前 Stage ${stage + 1} 结果已失效。`
        } />}
        {view?.run?.error && !running && <Alert type="error" showIcon message={view.run.error} />}
        <p className="analysis-note">开始分析会清空本阶段当前结果，并将最新保存的资料{stage === 1 || stage === 2 ? '及前序有效分析结果' : ''}发送给 DeepSeek。</p>
        {(view?.run || busy) && (
          <div className="analysis-run" aria-live="polite">
            <Tag color={running ? 'blue' : runStatus === 'succeeded' ? 'green' : 'error'}>
              {running ? '分析中' : runStatus && runLabels[runStatus]}
            </Tag>
            {view?.run && !busy && (
              <span>
                最近执行 · {view.run.model} · 输入 {view.run.input_tokens ?? '—'} Token · 输出 {view.run.output_tokens ?? '—'} Token
                {view.run.duration_ms !== null && ` · ${(view.run.duration_ms / 1000).toFixed(2)} 秒`}
              </span>
            )}
          </div>
        )}
        {!running && view?.result_at && (
          <p className="analysis-note">结果保存于 {new Date(view.result_at).toLocaleString('zh-CN')} · {view.result_model}</p>
        )}
        {stage === 0
          ? <Stage1Results result={running ? null : first.view?.result ?? null} />
          : stage === 1
            ? <Stage2Results result={running ? null : second.view?.result ?? null} />
            : stage === 2
              ? <Stage3Results result={running ? null : third.view?.result ?? null} />
              : <Stage4Results result={running ? null : fourth.view?.result ?? null} />}
      </div>
    </>
  )
}
