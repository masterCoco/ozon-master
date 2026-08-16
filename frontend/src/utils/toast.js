// 全局 Toast 事件总线
// 用法: import { toast } from '@/utils/toast'
//        toast.success('操作成功')
//        toast.error('操作失败')
//        toast.warning('注意')
//        toast.info('提示')

let handler = null

export function registerToastHandler(fn) {
  handler = fn
}

export const toast = {
  success(msg) { handler && handler('success', msg) },
  error(msg) { handler && handler('error', msg) },
  warning(msg) { handler && handler('warning', msg) },
  info(msg) { handler && handler('info', msg) },
}
