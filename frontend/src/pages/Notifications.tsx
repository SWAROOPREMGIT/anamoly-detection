import { useCallback } from 'react';
import { Bell } from 'lucide-react';
import { Link } from 'react-router-dom';
import { accountApi } from '../api/account';
import { Button, Empty, Message, PageHeader, Panel, Skeleton, Status, TextLink } from '../components/ui';
import { useQuery } from '../hooks/useQuery';
import { useAccount } from '../providers/Account';
import { formatScore, formatTime } from '../utils/formatters';

function deliveryTone(status: string) {
  if (status === 'sent' || status === 'delivered' || status === 'mocked') return 'success' as const;
  if (status === 'failed') return 'danger' as const;
  if (status === 'queued' || status === 'not_configured') return 'warning' as const;
  return 'neutral' as const;
}

function deliveryLabel(status: string) {
  switch (status) {
    case 'queued': return 'Pending';
    case 'sent': return 'Sent';
    case 'delivered': return 'Delivered';
    case 'failed': return 'Failed';
    case 'mocked': return 'Mocked (test)';
    case 'not_configured': return 'Not configured';
    default: return status;
  }
}

export default function Notifications() {
  const { user, notifications, unread, loading, error, markRead, markAllRead } = useAccount();
  const loadHistory = useCallback(
    (signal: AbortSignal) => user ? accountApi.history(signal) : Promise.resolve([]),
    [user],
  );
  const history = useQuery(loadHistory);

  if (loading) return <div className="stack">
    <PageHeader title="Notifications" description="Personal alerts for your associated cameras." />
    <Panel title="Notification history"><Skeleton label="Loading notifications" /></Panel>
  </div>;

  if (!user) return <div className="stack">
    <PageHeader title="Notifications" description="Personal alerts for your associated cameras." />
    <Panel title="Sign in required for personal notifications">
      <Empty title="No account signed in" icon={<Bell size={22} />}
        description="Notifications are optional. Sign in through My Account to receive alerts for your cameras."
        action={<Link to="/account" className="button button-primary">Open My Account</Link>} />
    </Panel>
  </div>;

  return <div className="stack">
    <PageHeader title="Notifications" description="Personal alerts for the cameras associated with your account."
      action={<Button onClick={() => void markAllRead()} disabled={unread === 0}>Mark all as read</Button>} />
    {error && <Message tone="danger">{error}</Message>}
    <Panel title="Notification history"
      action={<Status tone={unread > 0 ? 'warning' : 'success'}>{unread} unread</Status>}>
      {notifications.length ? <div className="table-scroll" role="region" tabIndex={0} aria-label="Notification history">
        <table>
          <thead><tr><th scope="col">Type</th><th scope="col">Camera</th><th scope="col">Confidence</th>
            <th scope="col">Received</th><th scope="col">Status</th>
            <th scope="col"><span className="visually-hidden">Actions</span></th></tr></thead>
          <tbody>{notifications.map(item => <tr key={item.id} className={item.read ? undefined : 'notification-unread'}>
            <td><Status tone={item.alertType === 'Fight' ? 'danger' : 'warning'}>{item.alertType}</Status></td>
            <td>{item.cameraName ?? item.cameraId ?? '—'}</td>
            <td className="mono">{formatScore(item.confidence)}</td>
            <td className="mono">{formatTime(item.createdAt)}</td>
            <td>{item.read ? 'Read' : 'Unread'}</td>
            <td className="table-end">{!item.read &&
              <Button variant="quiet" onClick={() => void markRead(item.id)}>Mark read</Button>}</td>
          </tr>)}</tbody>
        </table>
      </div> : <Empty title="No notifications yet" icon={<Bell size={22} />}
        description="Alerts from your associated cameras will appear here in real time." />}
      <div className="table-footer">
        <Link to="/account"><TextLink>Manage associated cameras</TextLink></Link>
      </div>
    </Panel>

    <Panel title="Channel delivery history"
      description="SMS, WhatsApp and email attempts for your account, with recipients masked."
      action={<Button onClick={() => history.reload()} disabled={history.loading}>Refresh</Button>}>
      {history.error ? <div className="panel-content"><Message tone="danger">{history.error}</Message></div>
        : history.loading && !history.data ? <Skeleton label="Loading delivery history" />
        : history.data?.length ? <div className="table-scroll" role="region" tabIndex={0} aria-label="Channel delivery history">
          <table>
            <thead><tr><th scope="col">Event</th><th scope="col">Type</th><th scope="col">Channel</th>
              <th scope="col">Recipient</th><th scope="col">Status</th><th scope="col">Provider ID</th>
              <th scope="col">Time</th><th scope="col">Error</th></tr></thead>
            <tbody>{history.data.map(item => <tr key={item.id}>
              <td className="mono">{item.eventId}</td>
              <td>{item.eventType ?? '—'}</td>
              <td>{item.channel}</td>
              <td className="mono">{item.recipient ?? '—'}</td>
              <td><Status tone={deliveryTone(item.status)}>{deliveryLabel(item.status)}</Status></td>
              <td className="mono">{item.providerMessageId ?? '—'}</td>
              <td className="mono">{formatTime(item.sentAt ?? item.createdAt)}</td>
              <td>{item.error ?? '—'}</td>
            </tr>)}</tbody>
          </table>
        </div> : <Empty title="No channel deliveries yet" icon={<Bell size={22} />}
          description="Verified contacts receive SMS, WhatsApp or email when an associated camera confirms an alert." />}
    </Panel>
  </div>;
}
