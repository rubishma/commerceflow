export default {
  server: { proxy: { '/api': 'http://127.0.0.1:8765', '/screenshots': 'http://127.0.0.1:8765' } },
  build: { chunkSizeWarningLimit: 1150 },
}
