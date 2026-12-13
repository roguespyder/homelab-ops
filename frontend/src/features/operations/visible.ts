export function visible(value: string) {
  return value.replace(
    /[\da-f]{8}-(?:[\da-f]{4}-){3}[\da-f]{12}/gi,
    'See technical details',
  )
}
