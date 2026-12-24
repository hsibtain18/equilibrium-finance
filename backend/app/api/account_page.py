"""A web page for deleting an account without the app, which app stores require."""

from fastapi import APIRouter
from fastapi.responses import HTMLResponse

from app.core.config import settings

router = APIRouter(include_in_schema=False)

_PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Delete your Equilibrium account</title>
<style>
  body { font-family: system-ui, sans-serif; max-width: 26rem; margin: 2rem auto; padding: 0 1rem; line-height: 1.5; }
  label { display: block; margin-top: 1rem; }
  input[type=email], input[type=password] { width: 100%; box-sizing: border-box; padding: .6rem; font: inherit; }
  button { margin-top: 1rem; padding: .7rem 1.2rem; font: inherit; border: 0; border-radius: .5rem;
           background: #ba1a1a; color: #fff; }
  button:disabled { opacity: .5; }
</style>
</head>
<body>
<h1>Delete your account</h1>
<p>This permanently removes your Equilibrium account and everything in it: accounts, transactions,
budgets, trips, friends, IOUs and receipts. It cannot be undone.</p>
<p>To keep a copy first, open the app and use Settings, then Export all data.</p>
<form id="form">
  <label>Email <input id="email" type="email" autocomplete="username" required></label>
  <label>Password <input id="password" type="password" autocomplete="current-password" required></label>
  <label><input id="sure" type="checkbox" required> I understand this cannot be undone.</label>
  <button id="go">Delete my account</button>
</form>
<p id="status" role="status"></p>
<p>Signed up with Google, or forgot your password? Open the app, choose <em>Forgot password?</em>
to set one, then return here.</p>
<script>
  const api = "__API__";
  const form = document.getElementById("form");
  const say = (text) => { document.getElementById("status").textContent = text; };
  const send = (path, body, token) => fetch(api + path, {
    method: "POST",
    headers: Object.assign({ "Content-Type": "application/json" }, token ? { Authorization: "Bearer " + token } : {}),
    body: JSON.stringify(body),
  });
  const reason = async (res) => {
    const data = await res.json().catch(() => ({}));
    return typeof data.detail === "string" ? data.detail : "Something went wrong. Please try again.";
  };
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const email = document.getElementById("email").value;
    const password = document.getElementById("password").value;
    document.getElementById("go").disabled = true;
    say("Working...");
    try {
      const signIn = await send("/auth/login", { email, password });
      if (!signIn.ok) throw new Error(await reason(signIn));
      const { access_token } = await signIn.json();
      const gone = await send("/me/delete", { password }, access_token);
      if (!gone.ok) throw new Error(await reason(gone));
      form.hidden = true;
      say("Your account and its data have been deleted.");
    } catch (error) {
      say(error.message);
      document.getElementById("go").disabled = false;
    }
  });
</script>
</body>
</html>
"""


@router.get("/delete-account", response_class=HTMLResponse)
def delete_account_page() -> HTMLResponse:
    return HTMLResponse(_PAGE.replace("__API__", settings.api_prefix))
