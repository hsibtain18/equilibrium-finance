"""The public privacy policy, which app stores require. The app links here.

Every statement below describes what the code does. Change it together with the code: a new service
that receives people's data, a new thing stored, or a different AI provider.
"""

from fastapi import APIRouter
from fastapi.responses import HTMLResponse

router = APIRouter(include_in_schema=False)

CONTACT_EMAIL = "privacy@usplit.app"
UPDATED = "31 December 2026"

_PAGE = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>USplit privacy policy</title>
<style>
  body {{ font-family: system-ui, sans-serif; max-width: 40rem; margin: 2rem auto; padding: 0 1rem; line-height: 1.6; }}
  h2 {{ font-size: 1.1rem; margin-top: 2rem; }}
  @media (prefers-color-scheme: dark) {{ body {{ background: #151817; color: #e6e6e6; }} a {{ color: #7fd1ba; }} }}
</style>
</head>
<body>
<h1>Privacy policy</h1>
<p>USplit is an app for tracking your own money and splitting expenses with friends.
Last updated {UPDATED}.</p>

<h2>What we keep</h2>
<ul>
<li><strong>Your profile:</strong> name, email, country and currency. Your password is stored only as a
one-way hash. If you sign in with Google, we also receive your name, email and profile picture link.</li>
<li><strong>What you enter:</strong> accounts, balances, transactions, categories, budgets, goals,
recurring payments, trips, friends and IOUs.</li>
<li><strong>Imported statements:</strong> we read the file and its password to list the transactions,
then discard both. We keep the transactions you choose to save and the file's name.</li>
<li><strong>AI entries:</strong> the text you type into the AI features is kept with your account.</li>
<li><strong>Notifications:</strong> an identifier for your phone, so we can send them.</li>
<li><strong>Server logs:</strong> requests to our server, including your IP address, for security and
fixing faults.</li>
</ul>

<h2>Who else receives it</h2>
<p>We do not sell your data, and the app has no ads or advertising trackers.</p>
<ul>
<li><strong>Other people on USplit:</strong> friends you split with and members of your trips see those
shared expenses. A friend request shows your name and email to the person you send it to.</li>
<li><strong>Render</strong> runs our server and <strong>Neon</strong> hosts our database, both in the
United States.</li>
<li><strong>Brevo</strong> sends our emails.</li>
<li><strong>Google</strong> handles Google sign-in, and delivers phone notifications through Firebase.
A notification can include names and amounts.</li>
<li><strong>DeepSeek</strong> powers the AI features. When you use them, what you type is sent to
DeepSeek with the names of your accounts, categories and friends, the date and your currency.
DeepSeek processes data in China under its own privacy policy. Do not use the AI features if you do
not want this.</li>
</ul>

<h2>On your phone</h2>
<p>The app keeps you signed in and saves a recent copy of your data so it works offline. Signing out
removes that copy, but entries you made offline that have not been sent yet stay on the phone until
you sign in again and they are sent. App lock is checked on your phone: your PIN and fingerprint are never sent to us.</p>

<h2>Your choices</h2>
<ul>
<li><strong>Get a copy:</strong> Settings, then Export all data.</li>
<li><strong>Clear your records:</strong> Settings, then Clear all data. This keeps your login and your AI
entries.</li>
<li><strong>Delete everything:</strong> delete your account in Settings, or on
<a href="/delete-account">this page</a>. This removes your profile, records and AI entries. Shared
expenses that other people recorded stay in their own records. Our database provider may keep
backup copies for a limited time.</li>
</ul>
<p>We keep your data until you delete it or your account.</p>

<h2>Security</h2>
<p>Data travels over an encrypted connection. No service can promise complete security.</p>

<h2>Changes and contact</h2>
<p>If this policy changes, we will update this page and its date. Questions:
<a href="mailto:{CONTACT_EMAIL}">{CONTACT_EMAIL}</a>.</p>
</body>
</html>
"""


@router.get("/privacy", response_class=HTMLResponse)
def privacy_page() -> HTMLResponse:
    return HTMLResponse(_PAGE)
