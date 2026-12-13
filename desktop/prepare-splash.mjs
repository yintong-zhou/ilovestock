// The splash runs before the web server. Ship only the browser bundle and the title font.
import { copyFileSync, mkdirSync } from 'node:fs'
import path from 'node:path'

const modules = path.join(import.meta.dirname, '../web/node_modules')
const assets = path.join(import.meta.dirname, 'splash-assets')
mkdirSync(assets, { recursive: true })
for (const [source, name] of [
  ['motion/dist/motion.js', 'motion.js'],
  ['motion/LICENSE.md', 'motion-LICENSE.md'],
  ['@fontsource/merriweather/files/merriweather-latin-700-normal.woff2', 'merriweather.woff2'],
  ['@fontsource/merriweather/LICENSE', 'merriweather-LICENSE'],
]) {
  copyFileSync(path.join(modules, source), path.join(assets, name))
}
