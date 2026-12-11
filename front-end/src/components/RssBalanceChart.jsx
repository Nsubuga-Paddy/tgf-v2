import { formatCompactUGX, formatUGX } from '../utils/format'

/**
 * Lightweight SVG area chart for month-end RSS balances (no chart library).
 */
export default function RssBalanceChart({ points = [] }) {
  if (!points.length) {
    return (
      <div className="rss-chart-empty">
        <p>Your balance chart will appear after the first contribution month.</p>
      </div>
    )
  }

  const width = 560
  const height = 180
  const padX = 12
  const padTop = 16
  const padBottom = 28
  const chartW = width - padX * 2
  const chartH = height - padTop - padBottom

  const values = points.map((p) => Number(p.balance) || 0)
  const maxVal = Math.max(...values, 1)
  const minVal = Math.min(...values, 0)
  const span = Math.max(maxVal - minVal, 1)

  const coords = points.map((p, i) => {
    const x =
      points.length === 1
        ? padX + chartW / 2
        : padX + (i / (points.length - 1)) * chartW
    const y = padTop + chartH - ((Number(p.balance) - minVal) / span) * chartH
    return { x, y, ...p }
  })

  const linePath = coords
    .map((c, i) => `${i === 0 ? 'M' : 'L'} ${c.x.toFixed(1)} ${c.y.toFixed(1)}`)
    .join(' ')

  const areaPath = [
    `M ${coords[0].x.toFixed(1)} ${(padTop + chartH).toFixed(1)}`,
    ...coords.map((c) => `L ${c.x.toFixed(1)} ${c.y.toFixed(1)}`),
    `L ${coords[coords.length - 1].x.toFixed(1)} ${(padTop + chartH).toFixed(1)}`,
    'Z',
  ].join(' ')

  const latest = coords[coords.length - 1]
  const firstLabel = coords[0]
  const midLabel = coords[Math.floor(coords.length / 2)]

  return (
    <div className="rss-chart">
      <div className="rss-chart-head">
        <div>
          <h4>Balance over time</h4>
          <p>Month-end cash balance in your retirement pot.</p>
        </div>
        <div className="rss-chart-latest">
          <span>Latest</span>
          <strong>{formatUGX(latest.balance)}</strong>
        </div>
      </div>
      <svg
        className="rss-chart-svg"
        viewBox={`0 0 ${width} ${height}`}
        role="img"
        aria-label="Retirement savings balance chart"
      >
        <defs>
          <linearGradient id="rssBalanceFill" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="var(--brand)" stopOpacity="0.35" />
            <stop offset="100%" stopColor="var(--brand)" stopOpacity="0.02" />
          </linearGradient>
        </defs>
        <path d={areaPath} fill="url(#rssBalanceFill)" />
        <path
          d={linePath}
          fill="none"
          stroke="var(--brand)"
          strokeWidth="2.5"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
        {coords.map((c) => (
          <circle
            key={c.id}
            cx={c.x}
            cy={c.y}
            r="3.5"
            fill="var(--bg)"
            stroke="var(--brand)"
            strokeWidth="2"
          >
            <title>
              {c.label}: {formatUGX(c.balance)}
            </title>
          </circle>
        ))}
        <text x={firstLabel.x} y={height - 8} textAnchor="start" className="rss-chart-axis">
          {firstLabel.label}
        </text>
        {points.length > 2 ? (
          <text x={midLabel.x} y={height - 8} textAnchor="middle" className="rss-chart-axis">
            {midLabel.label}
          </text>
        ) : null}
        {points.length > 1 ? (
          <text x={latest.x} y={height - 8} textAnchor="end" className="rss-chart-axis">
            {latest.label}
          </text>
        ) : null}
        <text x={padX} y={14} className="rss-chart-axis">
          {formatCompactUGX(maxVal)}
        </text>
      </svg>
    </div>
  )
}
