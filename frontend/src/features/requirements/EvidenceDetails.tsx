import type { Evidence } from './requirementsApi'

export function EvidenceDetails({ items }: { items: Evidence[] }) {
  if (!items.length) return null
  return (
    <details className="model-evidence">
      <summary>原文依据（{items.length}）</summary>
      {items.map((item, index) => (
        <blockquote key={index}>
          {item.excerpt}<cite>{item.source === 'document' ? '需求文档' : '原始 DDL'}</cite>
        </blockquote>
      ))}
    </details>
  )
}
