/** 链上存证核验视图中使用的交付单、哈希行与回条结构。 */

export type VerificationHashRow = {
  id: number
  '交付单号': string
  '哈希标识': string
  '交易哈希': string
  '区块高度': number | null
  '哈希完整度': string
  '签收状态': string
  '批准编号': string
  '领用回条号': string | null
  '签收受理回条号': string | null
  '结案记录号': string | null
  '回包状态': string | null
  '实际接收范围': string | null
  备注: string
  delivery: string
  hash: string
  height: number | null
  status: string
  完整度: string
}

export type DeliveryView = {
  '交付单号': string
  '交付类型': string
  '交付状态': string
  '审计记录号': string
  '哈希': VerificationHashRow[]
  '哈希完整度': { 总数: number; 完整: number; 缺高度: number; 完整率: string }
  '可办': string[]
  '待补': string[]
  '已受理': string[]
  '本单以外': string[]
  delivery_no: string
  items: VerificationHashRow[]
}

export type DeliveryReceipt = {
  回条号: string
  交付单号: string
  哈希标识: string
  交易哈希: string
  区块高度: number | null
  签收类型: string
  受理状态: string
  回包状态: string
  实际接收范围: string | null
  原领用回条号: string | null
  关联结案记录号: string | null
  发放时间: string
}

export type EvidenceApproval = {
  批准编号: string
  交付单号: string
  批准范围: string
  批准人: string
  批准状态: string
  批准时间: string
  备注: string
}

export type DeliveryEvidence = {
  交付单号: string
  审计记录号: string
  批准: EvidenceApproval[]
  approvals: EvidenceApproval[]
  批准数: number
  两个批准: string[]
  哈希完整度: { 总数: number; 完整: number; 缺高度: number }
  审计核对: { 审计记录号: string; 核对批准: string[]; 核对结果: string }
}

export type PendingItem = {
  交付单号: string
  哈希标识: string
  签收状态: string
  区块高度: number | null
  哈希完整度: string
  批准编号: string
  审计记录号: string
  领用回条号: string | null
  签收受理回条号: string | null
  结案记录号: string | null
  更新时间: string
}

export type VerificationActionPayload = {
  action: string
  values?: Record<string, string | number | boolean>
}

export type DeliveryDetail = VerificationHashRow & {
  所属交付单: string
  可执行动作: string[]
  领用回条: { 回条号: string; 区块高度: number | null } | null
  签收受理回条: DeliveryReceipt | null
}

export type VerificationActionResult = {
  ok: boolean
  message: string
  结案记录号?: string
  回条号?: string
  重复结案?: boolean
  已生效记录?: { 记录号: string; 入口: string }
  已受理?: boolean
  交付端确认?: string
  冲突?: boolean
  哈希?: VerificationHashRow
  补报?: VerificationHashRow
}
