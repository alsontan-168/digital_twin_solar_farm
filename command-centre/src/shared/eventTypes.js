// The platform's event names, as SSE `event:` names (shared by the page client and the shared event worker).
export const EVENT_TYPES = [
  'telemetry.tick', 'data.tick', 'string.status_changed', 'alarm.raised', 'alarm.cleared', 'anomaly.detected',
  'incident.created', 'incident.updated', 'incident.step', 'agent.status', 'handoff',
  'task.started', 'task.progress', 'task.completed', 'task.failed', 'approval.requested', 'approval.decided',
  'command.applied', 'command.verified', 'schedule.daily_review', 'ticket.updated', 'field.visit',
  'chat.message', 'isolation.updated', 'sim.reset', 'sim.branch',
  // names the platform actually sends (vsf_platform); the aliases below map them onto the ones above
  'anomaly.recovery_progress', 'command.failed', 'incident.stale', 'isolation.requested', 'isolation.decided', 'isolation.expired',
  'module.replacement_completed', 'optimizer.daily_review', 'report.submitted', 'routine.daily', 'routine.hourly',
  'routine.startup', 'routine.weekly', 'task.waiting', 'vendor_ticket.created', 'vendor_ticket.reply', 'vendor_ticket.visit', 'vendor_ticket.closed',
];
