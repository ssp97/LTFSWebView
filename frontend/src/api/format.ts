export function formatBytes(value: number | null | undefined): string {
  if (value === null || value === undefined) return '--'
  if (value === 0) return '0 B'
  const units = ['B', 'KiB', 'MiB', 'GiB', 'TiB', 'PiB']
  const index = Math.min(Math.floor(Math.log(value) / Math.log(1024)), units.length - 1)
  return `${(value / 1024 ** index).toFixed(index === 0 ? 0 : 2)} ${units[index]}`
}

export function formatDate(value: string | null | undefined): string {
  if (!value) return '--'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString(document.documentElement.lang || undefined)
}

export function formatNumber(value: number | null | undefined): string {
  return value === null || value === undefined ? '--' : value.toLocaleString(document.documentElement.lang || undefined)
}

export function formatLtoGeneration(value: number | null | undefined): string {
  return value === null || value === undefined ? 'LTO' : `LTO-${value}`
}
