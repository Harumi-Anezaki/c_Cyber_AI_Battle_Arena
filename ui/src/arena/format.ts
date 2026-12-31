import type { AttackAction, Llm, Source, Traffic } from './types'

export const percent = (value: number, digits = 0) => `${(value * 100).toFixed(digits)}%`
export const points = (value: number) => (Number.isInteger(value) ? String(value) : value.toFixed(1)).replace('-', '−')
export const sourceLabel = (source: Source) => (source === 'llm' ? 'LLM' : '代替ロジック')
/** 戦っているモデルの名前。配布元の名前は省く。 */
export function engineName({ ready, provider, model = '' }: Llm): string {
  if (!ready) return '代替ロジック'
  // 「sonnet」だけでは、何のモデルか分からない
  if (provider === 'claude' && !model.startsWith('claude')) return `Claude ${model.charAt(0).toUpperCase()}${model.slice(1)}`
  return model.split('/').at(-1)!
}

const ENCODINGS: Record<string, string> = {
  plain: 'そのまま', mixed_case: '大文字小文字を混ぜる', double_url: '二重のURL符号化', html_entity: 'HTMLの文字参照',
}

export function actionDetail(action: AttackAction, count = true): string {
  const where = action.source === 'shared_office' ? '共有IPに紛れる' : `IP ${action.ip_spread}個`
  const looks = action.client === 'tool' ? '検査ツールを名乗る' : 'ブラウザを名乗る'
  return [...(count ? [`${action.requests}件`] : []), ENCODINGS[action.encoding] ?? action.encoding, where, looks].join('・')
}

/** 「13 件」のような数と単位が、行の終わりで分かれないようにする。 */
export const tidy = (text: string) => text.replace(/(\d) (?=[件回個秒点人])/g, '$1\u00a0')

/** 通信の中身のうち、見分けに役立つ部分だけを取り出す。 */
export function payloadOf(request: Traffic): string {
  return request.body || request.query || request.client_ip
}
