import { useState } from 'react';

interface Props {
  cartIsEmpty: boolean;
  main?: boolean;
  disabled?: boolean;
  onReorder: () => void;
}

/** Fills the cart with an earlier order. Asks first if that would throw something away. */
export function ReorderButton({ cartIsEmpty, main, disabled, onReorder }: Props) {
  const [asking, setAsking] = useState(false);
  return (
    <button
      disabled={disabled}
      onClick={() => {
        if (cartIsEmpty || asking) {
          setAsking(false);
          onReorder();
        } else {
          setAsking(true);
        }
      }}
      onBlur={() => {
        setAsking(false);
      }}
      className={`button shrink-0 ${main ? 'button-main' : 'button-quiet'}`}
    >
      {asking ? 'Replace your cart?' : 'Order again'}
    </button>
  );
}
