import { isRtl, t } from './t';

/**
 * Sentences the server writes with names and amounts in them (notifications, tips, errors), as templates.
 * The first match wins, so the more specific one comes first. Checked by scripts/check-i18n.mjs.
 */
const SENTENCES = [
  'You have spent {0} of {1} {2} on {3} this month ({4}%).',
  '{0} budget exceeded',
  '{0} budget at {1}%',
  'Spent {0} of {1} ({2} over).',
  '{0} left for the rest of the month.',
  '{0} due today',
  '{0} is due tomorrow',
  '{0} due tomorrow',
  '{0} due in {1} days',
  '{0} {1} scheduled for {2}.',
  '{0} owes you {1}',
  'You owe {0} {1} {2}',
  'Open for {0} days. A friendly reminder might help.',
  'Spending {0}% faster than last month',
  '{0} so far vs {1} by day {2} last month.',
  'Nothing logged for {0} days',
  '{0} friend request waiting',
  '{0} friend requests waiting',
  'We told {0} you want to connect.',
  '{0} accepted your request. You can now split expenses and record IOUs together.',
  'You and {0} are now friends.',
  '{0} invited you to connect. Accept to start splitting expenses together.',
  'Friend request sent. We emailed {0}.',
  'Friend request sent. The email to {0} could not be delivered.',
  'Invitation emailed to {0}.',
  'Invitation saved, but the email to {0} could not be delivered. Share the link manually.',
  'Settled {0}; remaining {1}',
  '{0}: they owe {1}',
  '{0}: i owe {1}',
  'Received {0} with {1}; {2} still open.',
  'Paid {0} with {1}; {2} still open.',
  '{0} recorded your payment',
  '{0} paid you',
  '{0} recorded that you paid {1}.',
  '{0} recorded that they paid you {1}.',
  '{0} added a shared expense',
  '{0} added “{1}” for {2}. Your share: {3}.',
  '{0} added “{1}” for {2}.',
  '{0} added this ({1} total)',
  '{0} marked settled; IOUs created from balances',
  '{0} recurring entry recorded',
  '{0} recurring entries recorded',
  '{0} on {1}.',
  'You filed {0} under {1} before',
  'Used for this merchant {0} times',
  '{0} is a verified {1} merchant',
  'Transfer to {0}',
  'Only {0} is open. Enter that or less.',
  'A plan can have at most {0} steps.',
  "{0} has already been paid, so the amount can't be lower.",
  'The free plan has {0} active trips or groups at a time. Settle or delete one to add another.',
  'The free plan has {0} active repeating payments. Pause or delete one to add another.',
  'The free plan has {0} category budgets a month. Remove one to add another.',
  'The free plan has {0} savings goals. Delete one to add another.',
  'You have sent all {0} free reminders this month. WhatsApp messages are still free.',
  'The free plan shows the last {0} months of reports. Older entries are still in Transactions.',
  'You have used all {0} AI queries for now. The next one is available in {1}.',
  'This file is locked. Enter its password to open it.',
  "That password didn't open the file. Try again.",
  "We couldn't open this file. Download the statement again and try once more.",
  "This PDF is a scan or photo, so there is no text to read. Download the statement from your bank's app or website instead.",
  'Choose a PDF, Excel or CSV statement.',
  'This file is empty.',
  'This PDF is too long (max {0} pages).',
  "We couldn't find any transactions in this file.",
  'Too many files in a short time. Try again in a while.',
  'This import was already undone.',
  'Dates were read as day/month.',
  'Dates were read as month/day.',
  'Tick all',
  'Untick all',
  'From account',
  'To account',
  'Mobile',
  'Bank charges',
  'Profit',
  'Refunds',
];

let compiled: { text: string; pattern: RegExp }[] | null = null;

/**
 * Text that came from the server, in the app's language. Unknown sentences stay in English.
 * A note may be the user's own words, so with `note` only the server's "Transfer to …" is translated.
 */
export function fromServer(text: string | null | undefined, note = false): string {
  if (!text) return '';
  text = text.replace(/ \(\d{4}-\d{2}\)$/, ''); // the month the server adds so it only warns once
  if (!isRtl()) return text;
  if (note) return text.startsWith('Transfer to ') ? t('Transfer to {0}', text.slice(12)) : text;
  const whole = t(text);
  if (whole !== text) return whole;
  compiled ??= SENTENCES.map((s) => ({
    text: s,
    pattern: new RegExp(`^${s.replace(/[.*+?^$()|[\]\\]/g, '\\$&').replace(/\{\d\}/g, '(.+?)')}$`),
  }));
  for (const { text: sentence, pattern } of compiled) {
    const found = pattern.exec(text);
    if (found) return t(sentence, ...found.slice(1).map((part) => t(part)));
  }
  return text;
}
