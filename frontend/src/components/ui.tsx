import { useEffect, useId, useRef, type ButtonHTMLAttributes, type KeyboardEvent, type ReactNode } from 'react';
import { AlertCircle, ArrowUpRight, FileText, X } from 'lucide-react';

export type Tone = 'neutral' | 'success' | 'warning' | 'danger';

export function Button({ variant = 'secondary', className = '', ...props }: ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: 'primary' | 'secondary' | 'quiet' | 'danger';
}) {
  return <button type="button" className={['button', 'button-' + variant, className].join(' ')} {...props} />;
}

export function Status({ children, tone = 'neutral', dot = true }: { children: ReactNode; tone?: Tone; dot?: boolean }) {
  return <span className={'status tone-' + tone}>{dot && <span className="status-dot" aria-hidden />}{children}</span>;
}

export function Message({ children, tone = 'neutral', action }: { children: ReactNode; tone?: Tone; action?: ReactNode }) {
  return <div className={'message tone-' + tone} role={tone === 'danger' ? 'alert' : 'status'}>
    <AlertCircle size={17} aria-hidden /><div>{children}</div>{action}
  </div>;
}

export function PageHeader({ title, description, action }: { title: string; description?: string; action?: ReactNode }) {
  return <header className="page-heading">
    <div><h1>{title}</h1>{description && <p>{description}</p>}</div>
    {action && <div className="page-actions">{action}</div>}
  </header>;
}

export function Panel({ title, description, action, children, className = '' }: {
  title: string; description?: string; action?: ReactNode; children: ReactNode; className?: string;
}) {
  const id = useId();
  return <section className={'panel ' + className} aria-labelledby={id}>
    <div className="panel-heading">
      <div><h2 id={id}>{title}</h2>{description && <p>{description}</p>}</div>
      {action}
    </div>
    {children}
  </section>;
}

export function Empty({ title, description, icon = <FileText size={22} />, action }: {
  title: string; description?: string; icon?: ReactNode; action?: ReactNode;
}) {
  return <div className="empty">
    <div className="empty-icon" aria-hidden>{icon}</div>
    <h3>{title}</h3>{description && <p>{description}</p>}{action}
  </div>;
}

export function Skeleton({ label = 'Loading', rows = 3 }: { label?: string; rows?: number }) {
  return <div className="skeleton" role="status" aria-label={label}>
    {Array.from({ length: rows }, (_, row) => <span key={row} aria-hidden />)}
  </div>;
}

export function Details({ items }: { items: { label: string; value: ReactNode; mono?: boolean }[] }) {
  return <dl className="details">
    {items.map(({ label, value, mono }) => <div className="detail" key={label}>
      <dt>{label}</dt><dd className={mono ? 'mono' : undefined}>{value}</dd>
    </div>)}
  </dl>;
}

export function Metric({ icon, label, value, detail }: { icon?: ReactNode; label: string; value: ReactNode; detail?: string }) {
  return <div className="metric">
    <div className="metric-label">{icon && <span aria-hidden>{icon}</span>}{label}</div>
    <div className="metric-value mono">{value}</div>
    {detail && <p>{detail}</p>}
  </div>;
}

export function TextLink({ children }: { children: ReactNode }) {
  return <span className="text-link">{children}<ArrowUpRight size={14} aria-hidden /></span>;
}

export function Modal({ title, dismiss, children, drawer = false }: {
  title: string; dismiss: () => void; children: ReactNode; drawer?: boolean;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const id = useId();
  useEffect(() => {
    const element = dialog.current;
    const trigger = document.activeElement;
    element?.showModal();
    return () => {
      if (element?.open) element.close();
      if (trigger instanceof HTMLElement && trigger.isConnected) trigger.focus({ preventScroll: true });
    };
  }, []);
  return <dialog ref={dialog} className={drawer ? 'dialog drawer' : 'dialog'} aria-labelledby={id}
    onCancel={event => { event.preventDefault(); dismiss(); }}
    onClick={event => { if (event.target === dialog.current) dismiss(); }}>
    <div className="dialog-content">
      <header className="dialog-heading">
        <h2 id={id}>{title}</h2>
        <Button variant="quiet" className="icon-button" aria-label={'Close ' + title.toLowerCase()} onClick={dismiss}>
          <X size={19} aria-hidden />
        </Button>
      </header>
      <div className="dialog-body">{children}</div>
    </div>
  </dialog>;
}

export function Tabs<T extends string>({ id, options, selected, select, label }: {
  id: string; options: { value: T; label: string }[]; selected: T; select: (value: T) => void; label: string;
}) {
  function keyboard(event: KeyboardEvent<HTMLButtonElement>, index: number) {
    const count = options.length;
    const next = { ArrowLeft: (index + count - 1) % count, ArrowRight: (index + 1) % count, Home: 0, End: count - 1 };
    if (!(event.key in next)) return;
    event.preventDefault();
    const value = options[next[event.key as keyof typeof next]].value;
    select(value);
    document.getElementById(id + '-' + value)?.focus();
  }
  return <div className="tabs" role="tablist" aria-label={label}>
    {options.map((option, index) => <button type="button" key={option.value} role="tab"
      id={id + '-' + option.value} aria-selected={selected === option.value} aria-controls={id + '-panel'}
      tabIndex={selected === option.value ? 0 : -1}
      onClick={() => select(option.value)} onKeyDown={event => keyboard(event, index)}>{option.label}</button>)}
  </div>;
}

export function Confirm({ title, description, action, busy, dismiss, confirm, error }: {
  title: string; description: string; action: string; busy: boolean; dismiss: () => void; confirm: () => void; error: string | null;
}) {
  return <Modal title={title} dismiss={dismiss}>
    <p className="dialog-copy">{description}</p>
    {error && <Message tone="danger">{error}</Message>}
    <div className="dialog-actions">
      <Button onClick={dismiss}>Cancel</Button>
      <Button variant="danger" disabled={busy} onClick={confirm}>{busy ? 'Deleting…' : action}</Button>
    </div>
  </Modal>;
}
