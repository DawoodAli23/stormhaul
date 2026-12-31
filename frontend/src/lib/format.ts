const formatters = new Map<string, Intl.DateTimeFormat>()

/** Such as "Sat 2:05 PM CST", in the local time of the place. */
export function formatTime(moment: string | number, timeZone: string): string {
  let formatter = formatters.get(timeZone)
  if (!formatter) {
    formatter = new Intl.DateTimeFormat('en-US', {
      timeZone,
      weekday: 'short',
      hour: 'numeric',
      minute: '2-digit',
      timeZoneName: 'short',
    })
    formatters.set(timeZone, formatter)
  }
  return formatter.format(new Date(moment)).replace(',', '')
}

export function formatDuration(seconds: number): string {
  const minutes = Math.round(seconds / 60)
  return minutes < 60 ? `${minutes} min` : `${Math.floor(minutes / 60)} h ${minutes % 60} min`
}

export const formatNumber = (value: number) => Math.round(value).toLocaleString('en-US')

/** A value for a datetime-local input, some days from now at a given hour. */
export function localDateTime(daysAhead: number, hour: number): string {
  const date = new Date()
  date.setDate(date.getDate() + daysAhead)
  const pad = (value: number) => String(value).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(hour)}:00`
}
