import { CheckCircle2, CircleHelp, XCircle, type LucideIcon } from 'lucide-react'

import type { OfficerDecision } from '../../services/authority/types'

export const decisionIcons: Record<OfficerDecision, LucideIcon> = {
  confirm: CheckCircle2,
  dismiss: XCircle,
  request_info: CircleHelp,
}
