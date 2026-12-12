import { useState } from 'react';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { expect, test } from 'vitest';

function Toggle() {
  const [enabled, setEnabled] = useState(false);

  return (
    <button aria-pressed={enabled} onClick={() => setEnabled((current) => !current)} type="button">
      {enabled ? 'Enabled' : 'Disabled'}
    </button>
  );
}

test('Vitest renders React and handles a user interaction', async () => {
  const user = userEvent.setup();
  render(<Toggle />);

  const button = screen.getByRole('button', { name: 'Disabled' });
  expect(button).toBeInTheDocument();
  expect(button).toHaveAttribute('aria-pressed', 'false');

  await user.click(button);

  expect(screen.getByRole('button', { name: 'Enabled' })).toHaveAttribute('aria-pressed', 'true');
});
