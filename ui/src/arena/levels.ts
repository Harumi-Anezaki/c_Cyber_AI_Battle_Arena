/** 標的サーバーの 4 つの機能。画面では、塔の上の段から順に並ぶ。 */
export const LEVELS = [
  { path: '/api/login', name: 'ログイン' },
  { path: '/api/search', name: '検索' },
  { path: '/api/settings', name: '設定' },
  { path: '/admin', name: '管理' },
] as const

/** 通信の宛先が何段目か。どれでもなければ -1。 */
export const levelOf = (path: string) => LEVELS.findIndex((level) => path === level.path || path.startsWith(`${level.path}/`))
