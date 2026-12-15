import { Bell } from 'lucide-react';
import { Link } from 'react-router-dom';
import { Button, Empty, Message, PageHeader, Panel, Skeleton, Status, TextLink } from '../components/ui';
import { useAccount } from '../providers/Account';
import { formatScore, formatTime } from '../utils/formatters';

export default function Notifications() {
  const { user, notifications, unread, loading, error, markRead, markAllRead } = useAccount();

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
  </div>;
}
