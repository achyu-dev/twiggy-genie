import { useEffect, useState } from 'react';

type ServiceStatus = 'checking' | 'online' | 'offline';

const STATUS: Record<ServiceStatus, { label: string; dot: string }> = {
  checking: { label: 'Checking the service…', dot: 'bg-stone-400' },
  online: { label: 'Service is online', dot: 'bg-green-600' },
  offline: { label: 'Service is offline', dot: 'bg-red-600' },
};

function useServiceStatus(): ServiceStatus {
  const [status, setStatus] = useState<ServiceStatus>('checking');

  useEffect(() => {
    const controller = new AbortController();
    fetch('/health', { signal: controller.signal })
      .then((response) => {
        setStatus(response.ok ? 'online' : 'offline');
      })
      .catch(() => {
        if (!controller.signal.aborted) {
          setStatus('offline');
        }
      });
    return () => {
      controller.abort();
    };
  }, []);

  return status;
}

export function App() {
  const { label, dot } = STATUS[useServiceStatus()];

  return (
    <main className="flex min-h-dvh flex-col items-center justify-center gap-3 bg-stone-50 px-6 text-center text-stone-900 dark:bg-stone-950 dark:text-stone-100">
      <h1 className="text-3xl font-semibold tracking-tight">Twiggy Genie</h1>
      <p className="text-stone-600 dark:text-stone-400">Order food by chatting. Coming soon.</p>
      <p role="status" className="mt-4 flex items-center gap-2 text-sm">
        <span aria-hidden="true" className={`size-2 rounded-full ${dot}`} />
        {label}
      </p>
    </main>
  );
}
