// A curry-leaf sprig: the app's mark, and the picture on the login page.

const LEAF = 'M0 0C16 -14 44 -16 62 0C44 16 16 14 0 0Z';
const PAIRS = [0, 1, 2, 3, 4, 5, 6];

export function Logo({ className = '' }: { className?: string }) {
  return <img src="/favicon.svg" alt="" className={`size-8 ${className}`} />;
}

/** A large sprig, drawn from its stem outwards. Leaves get smaller towards the tip. */
export function Sprig({ className = '' }: { className?: string }) {
  return (
    <svg viewBox="0 0 400 640" aria-hidden="true" className={className}>
      <path
        d="M190 650C214 480 214 260 190 78"
        fill="none"
        stroke="#0f3a20"
        strokeWidth="7"
        strokeLinecap="round"
      />
      {PAIRS.map((pair) => {
        const y = 560 - pair * 74;
        const x = 207 - Math.abs(pair - 2.6) * 2.2;
        const size = 2.5 - pair * 0.17;
        return (
          <g key={pair}>
            <g
              transform={`translate(${String(x)} ${String(y)}) rotate(-28) scale(${String(size)})`}
            >
              <path d={LEAF} fill="#5fae6e" />
              <path d="M0 0C16 14 44 16 62 0Z" fill="#3f8f55" />
            </g>
            <g
              transform={`translate(${String(x)} ${String(y - 34)}) scale(-1 1) rotate(-28) scale(${String(size)})`}
            >
              <path d={LEAF} fill="#4b9c5f" />
              <path d="M0 0C16 14 44 16 62 0Z" fill="#2f7a46" />
            </g>
          </g>
        );
      })}
      <g transform="translate(190 82) rotate(-94) scale(1.3)">
        <path d={LEAF} fill="#f2bf3a" />
        <path d="M0 0C16 14 44 16 62 0Z" fill="#dba21c" />
      </g>
    </svg>
  );
}
