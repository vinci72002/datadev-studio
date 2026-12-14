import { useId } from 'react'
import type { Flow } from './solutionApi'

const nodeHeight = 64
const columnGap = 74
const rowGap = 20
const margin = 8

function positions(flow: Flow, nodeWidth: number) {
  const remaining = new Set(flow.nodes.map((node) => node.id))
  const coordinates = new Map<string, { x: number; y: number }>()
  let column = 0
  while (remaining.size) {
    const level = [...remaining].filter((id) =>
      flow.edges.every((edge) => edge.target !== id || !remaining.has(edge.source)),
    )
    if (!level.length) break
    level.forEach((id, row) => {
      coordinates.set(id, {
        x: margin + column * (nodeWidth + columnGap),
        y: margin + row * (nodeHeight + rowGap),
      })
      remaining.delete(id)
    })
    column += 1
  }
  return coordinates
}

export function SolutionFlow({ flow, label }: { flow: Flow; label: string }) {
  const nodeWidth = Math.max(162, ...flow.nodes.map((node) => 26 + 8 * (node.technical_name?.length ?? 0)))
  const coords = positions(flow, nodeWidth)
  const marker = `solution-arrow-${useId()}`
  const width = Math.max(0, ...[...coords.values()].map(({ x }) => x)) + nodeWidth + margin
  const height = Math.max(0, ...[...coords.values()].map(({ y }) => y)) + nodeHeight + margin
  const labels = new Map(flow.nodes.map((node) => [node.id, node.label]))

  return (
    <figure className="solution-flow" aria-label={label}>
      <div className="solution-flow-scroll">
        <div className="solution-flow-grid" style={{ width, height }}>
          <svg className="solution-flow-edges" width={width} height={height} aria-hidden="true">
            <defs>
              <marker id={marker} markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto">
                <path d="M 0 0 L 8 4 L 0 8 Z" fill="#6174bf" />
              </marker>
            </defs>
            {flow.edges.map((edge) => {
              const from = coords.get(edge.source)
              const to = coords.get(edge.target)
              if (!from || !to) return null
              const startX = from.x + nodeWidth
              const startY = from.y + nodeHeight / 2
              const targetY = to.y + nodeHeight / 2
              const middle = (startX + to.x) / 2
              return <path key={`${edge.source}/${edge.target}`}
                d={`M ${startX} ${startY} C ${middle} ${startY} ${middle} ${targetY} ${to.x - 3} ${targetY}`}
                stroke="#6174bf" fill="none" markerEnd={`url(#${marker})`} />
            })}
          </svg>
          {flow.nodes.map((node) => {
            const point = coords.get(node.id)
            return point && (
              <div className="solution-flow-node" key={node.id} title={node.description}
                style={{ left: point.x, top: point.y, width: nodeWidth, height: nodeHeight }}>
                {node.technical_name ? (
                  <div className="solution-flow-node-label">
                    <span>{node.label}</span>
                    <code>{node.technical_name}</code>
                  </div>
                ) : node.label}
              </div>
            )
          })}
        </div>
      </div>
      <details className="model-evidence">
        <summary>节点与依赖说明</summary>
        <ul>{flow.nodes.map((node) => (
          <li key={node.id}>
            <strong>{node.label}</strong>{node.technical_name && <> <code>{node.technical_name}</code></>} · {node.description}
          </li>
        ))}</ul>
        {flow.edges.length > 0 && <ul>{flow.edges.map((edge) => (
          <li key={`${edge.source}/${edge.target}`}>
            {labels.get(edge.source)} → {labels.get(edge.target)}{edge.label && ` · ${edge.label}`}
          </li>
        ))}</ul>}
      </details>
    </figure>
  )
}
