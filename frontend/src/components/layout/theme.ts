export const themes = ['RogueSpyder', 'Graphite', 'Daylight']
const key = 'roguespyder-ops.theme'

export function applyTheme(value = localStorage.getItem(key)) {
  const theme = value && themes.includes(value) ? value : themes[0]
  document.documentElement.dataset.theme = theme
  if (value === theme) localStorage.setItem(key, theme)
}
