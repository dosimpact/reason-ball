import { spawnSync } from 'node:child_process'
import { pathToFileURL } from 'node:url'

const plugin = spawnSync('docker', ['compose', 'version'], { stdio: 'ignore' }).status === 0
const command = plugin ? 'docker' : 'docker-compose'
const prefix = plugin ? ['compose'] : []

export function compose(args, env = process.env, capture = false) {
  const result = spawnSync(command, [...prefix, ...args], {
    env,
    encoding: 'utf8',
    stdio: capture ? ['ignore', 'pipe', 'inherit'] : 'inherit',
  })
  if (result.error) throw result.error
  if (result.status !== 0) throw new Error(`Compose ${args.join(' ')} exited with ${result.status ?? result.signal}`)
  return result.stdout?.trim()
}

if (process.argv[1] && pathToFileURL(process.argv[1]).href === import.meta.url) {
  compose(process.argv.slice(2))
}
