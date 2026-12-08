import { readFileSync } from 'node:fs'

const css = readFileSync(new URL('../src/panel.css', import.meta.url), 'utf8')
const themes = [...css.matchAll(/:root(?:\[data-theme="dark"\])?\s*\{([^}]+)\}/g)].slice(0, 2)
const moduleSource = readFileSync(new URL('../src/components/ModuleTag.tsx', import.meta.url), 'utf8')
const moduleColors = [...moduleSource.matchAll(/(\w+): '#([a-f\d]{6})'/gi)]
const pairs = [
  ...['ground', 'sheet', 'sheet-2'].flatMap(background =>
    [['ink', background], ['ink-2', background], ['accent', background],
      ['rule-2', background, 3]]),
  ['accent-ink', 'accent'], ['accent', 'accent-soft'], ['warm-ink', 'warm-soft'],
  ['stamp', 'stamp-soft'], ['good', 'good-soft'],
  ['warning', 'warning-soft'], ['info', 'info-soft'],
  ['ink', 'accent-soft'], ['ink', 'stamp-soft'], ['ink', 'warning-soft'],
  ['ink', 'info-soft'], ['ink-2', 'warning-soft'],
]
function luminance(hex) {
  const linear = hex.match(/\w{2}/g).map(component => {
    const srgb = Number.parseInt(component, 16) / 255
    return srgb <= .04045 ? srgb / 12.92 : ((srgb + .055) / 1.055) ** 2.4
  })
  return .2126 * linear[0] + .7152 * linear[1] + .0722 * linear[2]
}
for (const [index, [, block]] of themes.entries()) {
  const name = index === 0 ? 'light' : 'dark'
  const colors = Object.fromEntries([...block.matchAll(/--([\w-]+):\s*#([a-f\d]{6})\b/gi)].map(([, key, hex]) => [key, hex]))
  for (const [foreground, background, minimum = 4.5] of pairs) {
    const [low, high] = [luminance(colors[foreground]), luminance(colors[background])].sort((a, b) => a - b)
    const ratio = (high + .05) / (low + .05)
    if (ratio < minimum) {
      console.error(name, foreground, background, ratio.toFixed(2), '<', minimum)
      process.exitCode = 1
    }
  }
  for (const [, module, hex] of moduleColors) {
    const channels = value => value.match(/\w{2}/g).map(value => Number.parseInt(value, 16))
    const surface = channels(colors.sheet)
    const tint = channels(hex).map((value, index) =>
      Math.round(value * .16 + surface[index] * .84).toString(16).padStart(2, '0')).join('')
    const [low, high] = [luminance(colors.ink), luminance(tint)].sort((a, b) => a - b)
    if ((high + .05) / (low + .05) < 4.5) {
      console.error(name, module, 'module tint fails 4.5:1')
      process.exitCode = 1
    }
  }
  console.log(name + ': checked ' + pairs.length + ' token pairs and ' + moduleColors.length + ' module tags')
}
if (themes.length !== 2 || moduleColors.length !== 15) process.exitCode = 1
