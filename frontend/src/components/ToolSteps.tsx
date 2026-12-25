import { describeCall, describeResult, type Step } from '../lib/conversation';

/** What Genie did, one line per tool call. Opening a line shows exactly what was sent and what came back. */
export function ToolSteps({ steps }: { steps: Step[] }) {
  return (
    <ul className="grid border-l-2 border-line pl-3 text-[15px] text-muted">
      {steps.map((step) => (
        <li key={step.call.id}>
          <details className="group">
            <summary className="flex min-h-8 list-none items-center gap-2 hover:text-ink [&::-webkit-details-marker]:hidden">
              <svg
                viewBox="0 0 10 10"
                aria-hidden="true"
                className="size-2.5 shrink-0 fill-current transition-transform group-open:rotate-90"
              >
                <path d="M2 0 8 5 2 10Z" />
              </svg>
              <span className={`min-w-0 ${step.result ? '' : 'animate-breathe'}`}>
                {describeCall(step)}
              </span>
              <span
                className={`ml-auto shrink-0 pl-2 ${step.result?.ok === false ? 'text-chilli' : ''}`}
              >
                {describeResult(step)}
              </span>
            </summary>
            <div className="mb-2 grid gap-2 rounded-lg bg-panel p-3 text-[13px]">
              <Code title={step.call.name} value={step.call.arguments} />
              {step.result && <Code title="Result" value={step.result.result} />}
            </div>
          </details>
        </li>
      ))}
    </ul>
  );
}

function Code({ title, value }: { title: string; value: unknown }) {
  return (
    <div>
      <p className="font-semibold text-ink">{title}</p>
      <pre
        tabIndex={0}
        aria-label={title}
        className="max-h-56 overflow-auto break-words whitespace-pre-wrap"
      >
        {JSON.stringify(value, null, 2)}
      </pre>
    </div>
  );
}
