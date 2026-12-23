// The look of Dice UI stepper (https://github.com/sadmann7/diceui): numbered circles, a tick when done,
// a line between. Indicator only: the address bar already moves between steps. See THIRD_PARTY.md.
export function StepList({ steps, current, done }: { steps: string[]; current: number; done: string }) {
  return <ol className="checkout-steps">{steps.map((label, index) => <li key={label} aria-current={index === current ? "step" : undefined} data-done={index < current || undefined}>
    <span aria-hidden="true" className="step-dot">{index < current ? "✓" : index + 1}</span>
    <span>{label}{index < current && <span className="sr-only"> ({done})</span>}</span>
  </li>)}</ol>;
}
