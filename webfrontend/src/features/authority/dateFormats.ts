// Some browsers, Chrome among them, have no Sinhala date data and would silently write dates in English.
// Where the browser lacks the language, dates are written in numbers instead.
export function createDateFormats(language: string) {
  const supported = Intl.DateTimeFormat.supportedLocalesOf([language]).length > 0
  const month = supported ? 'short' : '2-digit'
  // English keeps its usual clock. Otherwise a 24-hour clock and numeric zone avoid "AM", "PM" and zone codes.
  const clock: Intl.DateTimeFormatOptions = language === 'en'
    ? { hour: '2-digit', minute: '2-digit', timeZoneName: 'short' }
    : { hour: '2-digit', minute: '2-digit', hourCycle: 'h23', timeZoneName: 'shortOffset' }

  const create = (options: Intl.DateTimeFormatOptions) => {
    const format = new Intl.DateTimeFormat(supported ? language : 'en-GB', { year: 'numeric', month, day: 'numeric', ...options })
    if (supported) return (date: Date) => format.format(date)
    return (date: Date) => {
      const part = Object.fromEntries(format.formatToParts(date).map(({ type, value }) => [type, value]))
      const day = `${part.year}-${part.month}-${part.day.padStart(2, '0')}`
      return part.hour ? `${day} ${part.hour}:${part.minute} ${part.timeZoneName}` : day
    }
  }

  // A calendar date has no time zone; formatting it as UTC keeps the same day everywhere.
  return { dateTime: create(clock), calendarDate: create({ timeZone: 'UTC' }) }
}
