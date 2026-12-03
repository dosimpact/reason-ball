const { createClient } = require('redis')

const client = createClient({
  url: process.env.REDIS_URL || 'redis://127.0.0.1:6379',
  socket: { connectTimeout: 2000, reconnectStrategy: false },
  disableOfflineQueue: true,
})
client.on('error', (error) => console.error('Redis:', error.message))

let connecting

async function getRedis() {
  if (client.isReady) return client

  connecting ??= client.connect().finally(() => {
    connecting = undefined
  })
  return connecting
}

module.exports = { getRedis }
