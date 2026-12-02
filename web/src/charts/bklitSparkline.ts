// Bklit UI Sparkline geometry, from the official sparkline registry item.
// https://ui.bklit.com/r/sparkline.json · MIT, see ../../public/bklit-license.txt.

const round = (value: number) => Math.round(value * 100) / 100

export function computeSparklineDomain(values: readonly number[]): [number, number] {
  let min = Infinity
  let max = -Infinity
  for (const value of values) {
    if (Number.isFinite(value)) {
      min = Math.min(min, value)
      max = Math.max(max, value)
    }
  }
  if (min === Infinity) return [-1, 1]
  return min === max ? [min - 1, max + 1] : [min, max]
}

/** Bklit's point layout for a price series with symmetric padding. */
export function computeSparklinePoints(values: readonly number[], width: number, height: number, padding: number, domain: [number, number]) {
  const innerWidth = width - 2 * padding
  const innerHeight = height - 2 * padding
  const [min, max] = domain
  const yOf = (value: number) => padding + innerHeight - ((value - min) / (max - min)) * innerHeight
  const step = values.length > 1 ? innerWidth / (values.length - 1) : 0
  const points = values.map((value, index) => ({
    x: padding + (values.length > 1 ? step * index : innerWidth / 2),
    y: yOf(value),
  }))
  return { points, yOf }
}

/** One SparkBar segment, with the corners away from the baseline rounded. */
export function buildSparklineBarSegment(cx: number, barWidth: number, y: number, baselineY: number, radius: number) {
  const height = Math.abs(baselineY - y)
  if (height === 0 || barWidth <= 0) return ''

  const x0 = round(cx - barWidth / 2)
  const x1 = round(cx + barWidth / 2)
  const r = Math.min(radius, barWidth / 2, height)
  const up = y < baselineY
  const tip = round(y)
  const base = round(baselineY)
  if (r <= 0) return `M${x0},${base}V${tip}H${x1}V${base}Z`

  const dir = up ? 1 : -1
  const rr = round(r)
  const sweep = up ? 1 : 0
  return (
    `M${x0},${base}V${round(tip + dir * r)}` +
    `A${rr},${rr} 0 0 ${sweep} ${round(x0 + r)},${tip}` +
    `H${round(x1 - r)}` +
    `A${rr},${rr} 0 0 ${sweep} ${x1},${round(tip + dir * r)}` +
    `V${base}Z`
  )
}
